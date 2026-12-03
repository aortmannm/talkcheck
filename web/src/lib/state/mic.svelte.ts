// The microphone on the start screen: device list, level meter, and the stream that the
// talk then records from (opened once, so the browser asks only once).
//
// A browser lists microphones by name only once the page may use one: before that Chrome
// gives a single entry without id or label, so the picker had nothing to offer and nothing
// asked for permission. The start screen therefore asks right away (`init`) unless the
// microphone is blocked, and keeps "Allow microphone" for when the prompt was dismissed.

import { levelMeter, listMicrophones, micConstraints, onlyBuiltInMics } from "#lib/core/capture.ts";
import { errorText, t } from "#lib/i18n/index.ts";
import { settings } from "./settings.svelte";

/** What the browser says about the microphone; "unknown" where it cannot tell (older Firefox). */
export type MicAccess = "granted" | "prompt" | "denied" | "unknown";

export class Mic {
	devices = $state<{ id: string; label: string }[]>([]);
	onlyBuiltIn = $state(false);
	level = $state(0);
	// a function, not the text, so it follows a language switch
	private noteFn = $state<() => string>(() => t.setup.speak);
	get note(): string {
		return this.noteFn();
	}
	meterOn = $state(false);
	access = $state<MicAccess>("unknown");
	stream: MediaStream | null = null;
	private stopMeter: (() => void) | null = null;

	/** Re-read the devices (also on plug/unplug). */
	list = async () => {
		try {
			const devs = await listMicrophones();
			this.onlyBuiltIn = onlyBuiltInMics(devs, matchMedia("(pointer: coarse)").matches);
			if (this.onlyBuiltIn) {
				settings.setMic("");
				return;
			}
			this.devices = devs.map((d) => ({
				id: d.deviceId,
				label: d.label || t.setup.micN({ id: d.deviceId.slice(0, 6) }),
			}));
		} catch {}
	};

	/**
	 * The start screen is open: list the devices and open the microphone, which makes the
	 * browser ask if it has not been allowed yet. Follows plugged devices and permission
	 * changes (allowed or blocked in the site settings). Returns the clean-up.
	 */
	init = (): (() => void) => {
		let alive = true;
		let perm: PermissionStatus | null = null;
		const onPerm = () => {
			if (!perm) return;
			this.access = perm.state;
			if (perm.state === "denied") {
				this.stop();
				this.noteFn = () => t.setup.micBlocked;
			} else if (perm.state === "granted" && !this.stream) this.start();
			this.list();
		};
		const md = navigator.mediaDevices;
		md?.addEventListener?.("devicechange", this.list); // headset plugged in or out
		(async () => {
			try {
				perm = (await navigator.permissions?.query({ name: "microphone" as PermissionName })) ?? null;
			} catch {} // Firefox before 131 does not know "microphone"
			if (!alive) return;
			if (perm) {
				this.access = perm.state;
				perm.addEventListener("change", onPerm);
			}
			await this.list();
			if (!alive || this.stream) return;
			if (this.access === "denied") this.noteFn = () => t.setup.micBlocked;
			else this.start();
		})();
		return () => {
			alive = false;
			md?.removeEventListener?.("devicechange", this.list);
			perm?.removeEventListener("change", onPerm);
		};
	};

	/** Open the microphone and show its level. False (with `note` set) if it is not available. */
	start = async (): Promise<boolean> => {
		if (!navigator.mediaDevices) {
			this.noteFn = () => t.setup.needsHttps;
			return false;
		}
		this.stop();
		try {
			this.stream = await navigator.mediaDevices.getUserMedia(micConstraints(settings.mic));
		} catch (e) {
			const err = e as Error;
			if (err.name === "NotAllowedError" || err.name === "SecurityError") {
				// blocked, or the prompt was dismissed (then the permission is still "prompt")
				if (this.access !== "prompt") this.access = "denied";
				this.noteFn = this.access === "denied" ? () => t.setup.micBlocked : () => t.setup.micAsk;
				return false;
			}
			if (!settings.mic) {
				this.noteFn = () => t.setup.micUnavailable({ why: errorText(e) });
				return false;
			}
			// the remembered microphone is gone (headset unplugged): fall back to the default one
			settings.setMic("");
			return this.start();
		}
		this.access = "granted";
		await this.list(); // now with names
		this.stopMeter = levelMeter(this.stream, (l) => {
			this.level = l;
		});
		this.meterOn = true;
		this.noteFn = () => t.setup.speak;
		return true;
	};

	/** Stop the meter; the stream stays open for the talk unless `release`. */
	stop(release = true) {
		this.stopMeter?.();
		this.stopMeter = null;
		this.meterOn = false;
		if (release && this.stream) {
			for (const tr of this.stream.getTracks()) tr.stop();
			this.stream = null;
		}
	}

	choose(id: string) {
		settings.setMic(id);
		this.stop();
		this.start();
	}

	/** Hand the open stream to the talk; the meter stops, the stream is the talk's now. */
	take(): MediaStream | null {
		const s = this.stream;
		this.stop(false);
		this.stream = null;
		return s;
	}
}

export const mic = new Mic();
