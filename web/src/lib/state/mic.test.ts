import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { t } from "#lib/i18n/index.ts";

// The start screen's microphone on a first visit: the browser must be asked, so that the
// picker can list the microphones by name (#mic-permission). No real devices: fakes below.

vi.mock("#lib/core/capture.ts", async (orig) => ({
	...(await orig<typeof import("#lib/core/capture.ts")>()),
	levelMeter: () => () => {}, // jsdom has no AudioContext
}));

const { Mic } = await import("./mic.svelte");

type Dev = { kind: string; deviceId: string; label: string };
const NAMED: Dev[] = [
	{ kind: "audioinput", deviceId: "default", label: "Default" },
	{ kind: "audioinput", deviceId: "usb1", label: "USB mic" },
	{ kind: "audioinput", deviceId: "int2", label: "Built-in mic" },
	{ kind: "audiooutput", deviceId: "spk", label: "Speakers" },
];
// what Chrome lists before the page may use a microphone
const HIDDEN: Dev[] = [{ kind: "audioinput", deviceId: "", label: "" }];

class FakePermission extends EventTarget {
	constructor(public state: PermissionState) {
		super();
	}
	set(state: PermissionState) {
		this.state = state;
		this.dispatchEvent(new Event("change"));
	}
}

let devices: Dev[];
let perm: FakePermission | null;
let answer: "allow" | "deny" | "dismiss";
let tracks: { stop: ReturnType<typeof vi.fn> }[];
let media: EventTarget & { getUserMedia: ReturnType<typeof vi.fn>; enumerateDevices: () => Promise<Dev[]> };

function define(name: string, value: unknown) {
	Object.defineProperty(navigator, name, { value, configurable: true });
}

beforeEach(() => {
	localStorage.clear();
	devices = HIDDEN;
	perm = new FakePermission("prompt");
	answer = "allow";
	tracks = [];
	media = Object.assign(new EventTarget(), {
		enumerateDevices: async () => devices,
		getUserMedia: vi.fn(async () => {
			if (answer !== "allow") {
				throw new DOMException(answer === "deny" ? "Permission denied" : "Permission dismissed", "NotAllowedError");
			}
			devices = NAMED;
			if (perm) perm.state = "granted";
			const track = { stop: vi.fn() };
			tracks.push(track);
			return { getTracks: () => [track] } as unknown as MediaStream;
		}),
	});
	define("mediaDevices", media);
	define("permissions", { query: async () => perm ?? Promise.reject(new TypeError("microphone")) });
	vi.stubGlobal("matchMedia", () => ({ matches: false }));
});

afterEach(() => {
	vi.unstubAllGlobals();
});

/** Let the promises in init() settle. */
const settle = () => new Promise((r) => setTimeout(r, 0));

describe("first visit", () => {
	it("asks for the microphone on load and then lists the devices by name", async () => {
		const mic = new Mic();
		const cleanup = mic.init();
		await settle();
		expect(media.getUserMedia).toHaveBeenCalledTimes(1);
		expect(mic.access).toBe("granted");
		expect(mic.devices).toEqual([
			{ id: "usb1", label: "USB mic" },
			{ id: "int2", label: "Built-in mic" },
		]);
		expect(mic.meterOn).toBe(true);
		cleanup();
	});

	it("asks too where the browser cannot tell the permission (older Firefox)", async () => {
		perm = null;
		const mic = new Mic();
		mic.init();
		await settle();
		expect(media.getUserMedia).toHaveBeenCalledTimes(1);
		expect(mic.devices).toHaveLength(2);
	});

	it("does not ask again when already allowed, and only opens one stream", async () => {
		devices = NAMED;
		perm = new FakePermission("granted");
		const mic = new Mic();
		mic.init();
		await settle();
		expect(media.getUserMedia).toHaveBeenCalledTimes(1);
		expect(mic.access).toBe("granted");
		mic.init(); // the start screen again after a talk: the stream is still open
		await settle();
		expect(media.getUserMedia).toHaveBeenCalledTimes(1);
	});

	it("does not ask when blocked, and says where to allow it", async () => {
		perm = new FakePermission("denied");
		const mic = new Mic();
		mic.init();
		await settle();
		expect(media.getUserMedia).not.toHaveBeenCalled();
		expect(mic.access).toBe("denied");
		expect(mic.note).toBe(t.setup.micBlocked);
		expect(mic.devices).toEqual([]);
	});

	it("keeps 'Allow microphone' when the prompt was dismissed, and it works on the second try", async () => {
		answer = "dismiss";
		const mic = new Mic();
		mic.init();
		await settle();
		expect(mic.access).toBe("prompt");
		expect(mic.note).toBe(t.setup.micAsk);
		expect(mic.meterOn).toBe(false);
		answer = "allow";
		expect(await mic.start()).toBe(true); // the button
		expect(mic.access).toBe("granted");
		expect(mic.devices).toHaveLength(2);
	});

	it("treats a refusal as blocked and does not ask a second time for the remembered mic", async () => {
		localStorage.setItem("mic", "usb1");
		answer = "deny";
		perm = null;
		const mic = new Mic();
		expect(await mic.start()).toBe(false);
		expect(media.getUserMedia).toHaveBeenCalledTimes(1);
		expect(mic.access).toBe("denied");
		expect(mic.note).toBe(t.setup.micBlocked);
	});
});

describe("permission changed in the site settings", () => {
	it("opens the microphone and refreshes the list once it is allowed", async () => {
		perm = new FakePermission("denied");
		const mic = new Mic();
		mic.init();
		await settle();
		expect(mic.devices).toEqual([]);
		devices = NAMED;
		perm.set("granted");
		await settle();
		expect(media.getUserMedia).toHaveBeenCalledTimes(1);
		expect(mic.devices).toHaveLength(2);
		expect(mic.meterOn).toBe(true);
	});

	it("stops the open stream when it is blocked", async () => {
		const mic = new Mic();
		mic.init();
		await settle();
		expect(tracks).toHaveLength(1);
		perm?.set("denied");
		await settle();
		expect(tracks[0]?.stop).toHaveBeenCalled();
		expect(mic.stream).toBeNull();
		expect(mic.meterOn).toBe(false);
		expect(mic.note).toBe(t.setup.micBlocked);
	});

	it("re-lists on devicechange, and stops listening after clean-up", async () => {
		const mic = new Mic();
		const cleanup = mic.init();
		await settle();
		devices = [...NAMED, { kind: "audioinput", deviceId: "bt", label: "Headset" }];
		media.dispatchEvent(new Event("devicechange"));
		await settle();
		expect(mic.devices.map((d) => d.id)).toContain("bt");
		cleanup();
		devices = NAMED;
		media.dispatchEvent(new Event("devicechange"));
		perm?.set("denied");
		await settle();
		expect(mic.devices.map((d) => d.id)).toContain("bt");
		expect(mic.meterOn).toBe(true);
	});
});
