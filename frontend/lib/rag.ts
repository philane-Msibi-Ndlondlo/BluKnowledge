import type { AskResponse } from "./api/types";

export type AnswerEvidenceState = "grounded" | "insufficient" | "unverified";

export function getAnswerEvidenceState(response: AskResponse): AnswerEvidenceState {
  if (response.citations.length > 0) return "grounded";
  if (response.answer === "Unable to verify the source references.") return "unverified";
  return "insufficient";
}
