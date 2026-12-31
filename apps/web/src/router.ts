/** The cockpit routes (D-3.3). One parser, so navigation and rendering agree. */

export type Route =
  | { readonly name: "board" }
  | { readonly name: "cockpit"; readonly ticketId: string }
  | { readonly name: "inbox" }
  | { readonly name: "team" }
  | { readonly name: "metrics" }
  | { readonly name: "repositories" }
  | { readonly name: "settings" }
  | { readonly name: "onboarding" };

export const NAV: ReadonlyArray<{ readonly name: "board" | "inbox" | "team" | "metrics"; readonly path: string; readonly label: string }> = [
  { name: "board", path: "/", label: "Flow Board" },
  { name: "inbox", path: "/inbox", label: "Inbox" },
  { name: "team", path: "/team", label: "Team" },
  { name: "metrics", path: "/metrics", label: "Metrics" },
];

export function parseRoute(pathname: string): Route {
  const trimmed = pathname.replace(/\/+$/, "") || "/";
  if (trimmed === "/inbox") return { name: "inbox" };
  if (trimmed === "/team") return { name: "team" };
  if (trimmed === "/metrics") return { name: "metrics" };
  if (trimmed === "/repositories") return { name: "repositories" };
  if (trimmed === "/settings") return { name: "settings" };
  if (trimmed === "/onboarding") return { name: "onboarding" };
  const ticket = /^\/t\/([^/]+)$/.exec(trimmed);
  if (ticket?.[1] !== undefined) return { name: "cockpit", ticketId: decodeURIComponent(ticket[1]) };
  return { name: "board" };
}

export function routePath(route: Route): string {
  switch (route.name) {
    case "cockpit":
      return `/t/${encodeURIComponent(route.ticketId)}`;
    case "inbox":
      return "/inbox";
    case "team":
      return "/team";
    case "metrics":
      return "/metrics";
    case "repositories":
      return "/repositories";
    case "settings":
      return "/settings";
    case "onboarding":
      return "/onboarding";
    case "board":
      return "/";
  }
}
