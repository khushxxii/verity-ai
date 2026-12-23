import { screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api";
import { uploadDocument } from "@/lib/upload";
import { makeCollection, makeDocument, makeMe } from "@/test/data";
import { renderApp } from "@/test/render";
import { stubServer } from "@/test/server";

import { UploadView } from "./upload-view";

const pdf = (name = "leave-policy.pdf") => new File(["%PDF-1.7"], name);

// The transfer itself uses XMLHttpRequest, which the end-to-end test covers.
vi.mock("@/lib/upload", async (original) => ({ ...(await original()), uploadDocument: vi.fn() }));

describe("uploading", () => {
  const send = vi.mocked(uploadDocument);
  beforeEach(() => {
    send.mockReset();
  });

  it("sends the file to the chosen collection and follows its indexing", async () => {
    stubServer({
      "GET /collections": [
        makeCollection(),
        makeCollection({ id: "col-2", name: "Finance", visibility: "restricted" }),
        makeCollection({ id: "col-3", name: "Read only", can_write: false }),
      ],
      "GET /documents/doc-1": makeDocument({ status: "indexed" }),
    });
    send.mockImplementation(async (_file, _collection, onProgress) => {
      onProgress(1);
      return makeDocument({ status: "uploaded" });
    });
    const { user } = renderApp(<UploadView />, makeMe());

    const collection = await screen.findByLabelText("Collection");
    await waitFor(() => expect(collection).toBeEnabled());
    expect(screen.queryByRole("option", { name: "Read only" })).not.toBeInTheDocument();
    await user.selectOptions(collection, "Finance (restricted)");
    await user.upload(screen.getByLabelText("Files to upload"), pdf());

    expect(await screen.findByText("Indexed")).toBeVisible();
    expect(screen.getByRole("link", { name: "Open" })).toHaveAttribute("href", "/documents/doc-1");
    expect(send).toHaveBeenCalledWith(expect.any(File), "col-2", expect.any(Function));
  });

  it("refuses a file it cannot read without sending it", async () => {
    stubServer({ "GET /collections": [makeCollection()] });
    const { user } = renderApp(<UploadView />, makeMe());
    await screen.findByRole("option", { name: "General" });
    await user.upload(screen.getByLabelText("Files to upload"), pdf("setup.exe"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only PDF, DOCX, TXT and Markdown");
    expect(send).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByText("setup.exe")).not.toBeInTheDocument();
  });

  it("links a duplicate to the existing document and still sends the next file", async () => {
    stubServer({
      "GET /collections": [makeCollection()],
      "GET /documents/doc-2": makeDocument({ id: "doc-2" }),
    });
    send
      .mockRejectedValueOnce(
        new ApiError(409, "duplicate_document", "This file is already here.", {
          document_id: "doc-9",
        }),
      )
      .mockResolvedValueOnce(makeDocument({ id: "doc-2" }));
    const { user } = renderApp(<UploadView />, makeMe());
    await screen.findByRole("option", { name: "General" });
    await user.upload(screen.getByLabelText("Files to upload"), [pdf(), pdf("other.pdf")]);
    expect(await screen.findByRole("link", { name: "Open it" })).toHaveAttribute(
      "href",
      "/documents/doc-9",
    );
    expect(await screen.findByText("Indexed")).toBeVisible();
  });

  it("offers a viewer no upload", async () => {
    stubServer({ "GET /collections": [makeCollection({ can_write: false })] });
    renderApp(<UploadView />, makeMe("viewer"));
    expect(await screen.findByText("You cannot upload documents")).toBeVisible();
    expect(screen.queryByLabelText("Files to upload")).not.toBeInTheDocument();
  });
});
