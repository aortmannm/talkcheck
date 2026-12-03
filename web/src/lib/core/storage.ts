// localStorage that never throws (private mode, blocked storage): the page keeps working.

export const storage = {
	get<T>(key: string, fallback: T): T {
		try {
			const v = localStorage.getItem(key);
			return v == null ? fallback : (JSON.parse(v) as T);
		} catch {
			return fallback;
		}
	},
	set(key: string, value: unknown): void {
		try {
			localStorage.setItem(key, JSON.stringify(value));
		} catch {}
	},
	raw(key: string): string | null {
		try {
			return localStorage.getItem(key);
		} catch {
			return null;
		}
	},
	setRaw(key: string, value: string): void {
		try {
			localStorage.setItem(key, value);
		} catch {}
	},
	remove(key: string): void {
		try {
			localStorage.removeItem(key);
		} catch {}
	},
};
