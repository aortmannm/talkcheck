import adapter from "@sveltejs/adapter-static";
import { sveltekit } from "@sveltejs/kit/vite";
import { svelteTesting } from "@testing-library/svelte/vite";
import { defineConfig } from "vitest/config";

// The Python app (uvicorn on 8443, self-signed) answers /api and /ws during `npm run dev`.
const backend = process.env.TALKCHECK_URL ?? "https://127.0.0.1:8443";

export default defineConfig({
	plugins: [
		sveltekit({
			// A single-page app: no server rendering, every unknown path gets 200.html,
			// which the Python app serves (see app/talkcheck/api/web.py).
			adapter: adapter({ pages: "build", assets: "build", fallback: "200.html", strict: true }),
		}),
		svelteTesting(),
	],
	server: {
		// the language files live at the repository root (the Python app reads them too)
		fs: { allow: ["../locales"] },
		proxy: {
			"/api": { target: backend, secure: false },
			"/ws": { target: backend, secure: false, ws: true },
		},
	},
	test: {
		include: ["src/**/*.test.ts"],
		environment: "jsdom",
		setupFiles: ["src/test-setup.ts"],
	},
});
