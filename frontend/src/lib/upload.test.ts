import { describe, expect, it } from "vitest";

import { checkFile } from "./upload";

describe("checkFile", () => {
  it.each([
    ["policy.pdf", 10, null],
    ["POLICY.DOCX", 10, null],
    ["policy.exe", 10, "Only PDF, DOCX, TXT and Markdown files can be uploaded."],
    ["policy.pdf", 0, "The file is empty."],
    ["policy.pdf", 1024 * 1024 + 1, "The file is larger than the 1 MB limit."],
  ])("%s of %i bytes", (name, size, expected) => {
    expect(checkFile(new File(["x".repeat(size)], name), 1024 * 1024)).toBe(expected);
  });
});
