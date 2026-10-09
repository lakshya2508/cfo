import { NextRequest, NextResponse } from "next/server";

type RouteContext = { params: Promise<{ path: string[] }> };

async function forward(request: NextRequest, context: RouteContext) {
  const { path } = await context.params;
  const base = process.env.API_BASE_URL ?? "http://localhost:8000";
  const target = new URL(`/${path.map(encodeURIComponent).join("/")}${request.nextUrl.search}`, base);
  const headers = new Headers();
  const accept = request.headers.get("accept");
  if (accept) headers.set("accept", accept);
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType);
  if (path[0] === "analysis" && path[1] === "query") {
    const token = request.cookies.get("ai_finance_session")?.value;
    if (!token) return NextResponse.json({ detail: "Sign in to run an analysis" }, { status: 401 });
    headers.set("authorization", `Bearer ${token}`);
  }
  try {
    const response = await fetch(target, {
      method: request.method,
      headers,
      body: request.method === "GET" || request.method === "HEAD" ? undefined : await request.text(),
      cache: "no-store",
      signal: AbortSignal.timeout(12_000),
    });
    return new NextResponse(response.body, {
      status: response.status,
      headers: {
        "content-type": response.headers.get("content-type") ?? "application/json",
        "cache-control": "no-store",
      },
    });
  } catch {
    return NextResponse.json(
      { detail: "The ai.finance API is unavailable. Start the API and try again." },
      { status: 503 },
    );
  }
}

export const GET = forward;
export const POST = forward;
