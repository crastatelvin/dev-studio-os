import { apiFetch } from "./api";

export interface NotificationItem {
  readonly id: string;
  readonly category: string;
  readonly severity: string;
  readonly title: string;
  readonly body: string;
  readonly ticket_id: string | null;
  readonly escalation_id: string | null;
  readonly href: string;
  readonly created_at: string | null;
  readonly read: boolean;
}

export interface NotificationList {
  readonly unread_count: number;
  readonly items: ReadonlyArray<NotificationItem>;
}

export async function fetchNotifications(): Promise<NotificationList> {
  return apiFetch<NotificationList>("/api/v1/notifications");
}

export async function markNotificationRead(notificationId: string): Promise<{ readonly unread_count: number }> {
  return apiFetch<{ readonly unread_count: number }>(
    "/api/v1/notifications/" + encodeURIComponent(notificationId) + "/read",
    { method: "POST" },
  );
}

export async function markAllNotificationsRead(): Promise<{ readonly unread_count: number }> {
  return apiFetch<{ readonly unread_count: number }>("/api/v1/notifications/read-all", {
    method: "POST",
  });
}
