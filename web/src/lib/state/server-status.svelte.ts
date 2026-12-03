// The start page's status light: polls /api/status every 5 s while the setup is shown.

import { api } from "#lib/api/client.ts";
import { sttText, t } from "#lib/i18n/index.ts";

export type Light = "" | "ok" | "warn" | "bad";

class ServerStatus {
	light = $state<Light>("");
	// a function, not the text: a language switch must show at once, not with the next poll
	private msg = $state<() => string>(() => t.bar.checking);
	get text(): string {
		return this.msg();
	}
	private timer: ReturnType<typeof setTimeout> | undefined;
	private running = false;

	start() {
		if (this.running) return;
		this.running = true;
		this.poll();
	}

	stop() {
		this.running = false;
		clearTimeout(this.timer);
	}

	private poll = async () => {
		try {
			const s = await api.status();
			if (s.judge === "pulling")
				this.set("warn", () => t.bar.pullingJudge({ model: s.judge_model, progress: s.judge_message }));
			else if (s.stt === "ready" && s.judge !== "unreachable")
				this.set("ok", () => (s.judge === "ready" ? t.bar.ready : t.bar.readyCold));
			else if (s.stt === "gpu_full") this.set("warn", () => t.bar.gpuBusy);
			else if (["loading", "unloaded", "connecting"].includes(s.stt)) this.set("", () => t.bar.loadingStt);
			else if (s.judge === "unreachable") this.set("bad", () => t.bar.judgeUnreachable);
			else this.set("bad", () => sttText(s.stt, s.stt_message));
		} catch {
			this.set("bad", () => t.bar.serverUnreachable);
		}
		if (this.running) this.timer = setTimeout(this.poll, 5000);
	};

	private set(light: Light, msg: () => string) {
		this.light = light;
		this.msg = msg;
	}
}

export const serverStatus = new ServerStatus();
