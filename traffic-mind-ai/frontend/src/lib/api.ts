export class ApiError extends Error {
  status: number;
  fields?: { field: string; error: string }[];
  constructor(message: string, status: number, fields?: { field: string; error: string }[]) {
    super(message); this.status = status; this.fields = fields;
  }
}

async function parse(r: Response) {
  const text = await r.text();
  let body: any = null;
  try { body = text ? JSON.parse(text) : null; } catch { body = text; }
  if (!r.ok) {
    const d = body?.detail;
    if (Array.isArray(d)) {
      const fields = d.map((x: any) => ({ field: x.field ?? (x.loc ? x.loc.slice(1).join(".") : "?"), error: x.error ?? x.msg ?? "invalid" }));
      throw new ApiError(fields.map((f) => `${f.field}: ${f.error}`).join("; "), r.status, fields);
    }
    throw new ApiError(typeof d === "string" ? d : `Request failed (${r.status})`, r.status);
  }
  return body;
}

export const api = {
  get: <T = any>(path: string): Promise<T> => fetch(`/api${path}`).then(parse),
  post: <T = any>(path: string, body?: unknown): Promise<T> =>
    fetch(`/api${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) }).then(parse),
  put: <T = any>(path: string, body: unknown): Promise<T> =>
    fetch(`/api${path}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then(parse),
  upload: <T = any>(path: string, file: File): Promise<T> => {
    const fd = new FormData(); fd.append("file", file);
    return fetch(`/api${path}`, { method: "POST", body: fd }).then(parse);
  },
};
