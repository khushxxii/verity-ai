import { ApiError, toApiError } from "./api";
import type { DocumentItem } from "./types";

export const ACCEPTED_EXTENSIONS = [".pdf", ".docx", ".txt", ".md", ".markdown"];

/** Checks that save a pointless upload. The server repeats them and has the final say. */
export function checkFile(file: File, maxBytes: number): string | null {
  const name = file.name.toLowerCase();
  if (!ACCEPTED_EXTENSIONS.some((extension) => name.endsWith(extension))) {
    return "Only PDF, DOCX, TXT and Markdown files can be uploaded.";
  }
  if (file.size === 0) return "The file is empty.";
  if (file.size > maxBytes) {
    return `The file is larger than the ${Math.floor(maxBytes / 1024 / 1024)} MB limit.`;
  }
  return null;
}

/** Uses XMLHttpRequest because fetch cannot report upload progress. */
export function uploadDocument(
  file: File,
  collectionId: string,
  onProgress: (share: number) => void,
): Promise<DocumentItem> {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    form.append("collection_id", collectionId);
    form.append("file", file);
    const request = new XMLHttpRequest();
    request.open("POST", "/api/v1/documents");
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(event.loaded / event.total);
    };
    request.onload = () => {
      if (request.status >= 200 && request.status < 300) {
        resolve(JSON.parse(request.responseText) as DocumentItem);
      } else {
        reject(toApiError(request.status, request.responseText));
      }
    };
    request.onerror = () =>
      reject(new ApiError(0, "network", "The upload was interrupted. Check your connection."));
    request.send(form);
  });
}
