export interface ShareRequest {
  organizationId: string;
  workspaceId: string;
  documentId: string;
  documentTitle: string;
  recipientEmail: string;
  recipientName: string;
  message: string;
  permission: "view" | "comment" | "edit";
}

export interface ShareResult {
  status: "shared" | "failed";
  sharedAt: string;
}

export async function shareDocument(
  request: ShareRequest,
): Promise<ShareResult> {
  const response = await fetch(`/api/documents/${request.documentId}/shares`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      recipient: request.recipientEmail,
      permission: request.permission,
      message: request.message,
    }),
  });

  if (!response.ok) {
    return { status: "failed", sharedAt: new Date().toISOString() };
  }

  return { status: "shared", sharedAt: new Date().toISOString() };
}
