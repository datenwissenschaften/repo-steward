export interface SessionInfo {
  csrf: string;
  vapid: string;
}

export async function sessionInfo(): Promise<SessionInfo> {
  const response = await fetch("/session", { credentials: "same-origin" });
  if (response.status === 401) {
    window.location.assign("/login");
  }
  if (!response.ok) {
    throw new Error(`The session did not load: ${response.status}`);
  }
  return (await response.json()) as SessionInfo;
}

export async function post(path: string, body: unknown, csrf: string): Promise<void> {
  const response = await fetch(path, {
    method: "POST",
    credentials: "same-origin",
    headers: { "content-type": "application/json", "x-csrf-token": csrf },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw new Error(`${path} answered ${response.status}`);
  }
}
