import { apiFetch } from "./api";

export interface ReviewComment {
  readonly id: string;
  readonly ticket_id: string;
  readonly file_path: string;
  readonly line: number;
  readonly side: "old" | "new";
  readonly body: string;
  readonly author: string;
  readonly resolved_at: string | null;
  readonly parent_id: string | null;
  readonly created_at: string;
}

export interface ReviewCommentInput {
  readonly file_path: string;
  readonly line: number;
  readonly side: "old" | "new";
  readonly body: string;
  readonly parent_id?: string;
}

export async function fetchReviewComments(ticketId: string): Promise<ReviewComment[]> {
  return apiFetch<ReviewComment[]>("/api/v1/tickets/" + encodeURIComponent(ticketId) + "/comments");
}

export async function createReviewComment(
  ticketId: string,
  input: ReviewCommentInput,
): Promise<ReviewComment> {
  return apiFetch<ReviewComment>("/api/v1/tickets/" + encodeURIComponent(ticketId) + "/comments", {
    method: "POST",
    body: input,
  });
}

export async function resolveReviewComment(
  ticketId: string,
  commentId: string,
): Promise<ReviewComment> {
  return apiFetch<ReviewComment>(
    "/api/v1/tickets/" + encodeURIComponent(ticketId) + "/comments/" + encodeURIComponent(commentId) + "/resolve",
    { method: "POST" },
  );
}
