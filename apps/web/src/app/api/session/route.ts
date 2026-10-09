import { NextRequest, NextResponse } from "next/server";

const COOKIE_NAME = "ai_finance_session";
const API_BASE = process.env.API_BASE_URL ?? "http://localhost:8000";

function originAllowed(request: NextRequest) {
  const origin = request.headers.get("origin");
  return origin === null || origin === request.nextUrl.origin;
}

export async function POST(request: NextRequest) {
  if (!originAllowed(request)) return NextResponse.json({ detail: "Origin is not allowed" }, { status: 403 });
  let credentials: unknown;
  try {
    credentials = await request.json();
  } catch {
    return NextResponse.json({ detail: "Invalid login request" }, { status: 400 });
  }
  try {
    const upstream = await fetch(`${API_BASE}/auth/token`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(credentials),
      cache: "no-store",
      signal: AbortSignal.timeout(8_000),
    });
    const result = await upstream.json();
    if (!upstream.ok) return NextResponse.json({ detail: result.detail ?? "Login failed" }, { status: upstream.status });
    const response = NextResponse.json({ authenticated: true, scopes: result.scopes, expires_at: result.expires_at });
    response.cookies.set(COOKIE_NAME, result.access_token, {
      httpOnly: true,
      secure: process.env.NODE_ENV === "production",
      sameSite: "lax",
      path: "/",
      maxAge: result.expires_in ?? Math.max(1, result.expires_at - Math.floor(Date.now() / 1000)),
    });
    return response;
  } catch {
    return NextResponse.json({ detail: "Authentication service unavailable" }, { status: 503 });
  }
}

export async function GET(request: NextRequest) {
  const token = request.cookies.get(COOKIE_NAME)?.value;
  if (!token) return NextResponse.json({ authenticated: false }, { status: 401 });
  try {
    const upstream = await fetch(`${API_BASE}/auth/me`, {
      headers: { authorization: `Bearer ${token}` },
      cache: "no-store",
      signal: AbortSignal.timeout(5_000),
    });
    const result = await upstream.json();
    if (!upstream.ok) {
      const response = NextResponse.json({ authenticated: false }, { status: upstream.status });
      if (upstream.status === 401) response.cookies.delete(COOKIE_NAME);
      return response;
    }
    return NextResponse.json({ authenticated: true, user_id: result.user_id, scopes: result.scopes, expires_at: result.expires_at });
  } catch {
    return NextResponse.json({ authenticated: false, detail: "Authentication service unavailable" }, { status: 503 });
  }
}

export async function DELETE(request: NextRequest) {
  if (!originAllowed(request)) return NextResponse.json({ detail: "Origin is not allowed" }, { status: 403 });
  const token = request.cookies.get(COOKIE_NAME)?.value;
  let status = 204;
  if (token) {
    try {
      const upstream = await fetch(`${API_BASE}/auth/logout`, {
        method: "POST",
        headers: { authorization: `Bearer ${token}` },
        cache: "no-store",
        signal: AbortSignal.timeout(5_000),
      });
      if (!upstream.ok) status = upstream.status;
    } catch {
      status = 503;
    }
  }
  const response = new NextResponse(null, { status });
  response.cookies.delete(COOKIE_NAME);
  return response;
}
