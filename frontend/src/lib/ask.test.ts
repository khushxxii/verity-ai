import { describe, expect, it } from "vitest";

import { readEvents } from "./ask";

function streamOf(...chunks: Uint8Array[]) {
  return new ReadableStream<Uint8Array>({
    start(controller) {
      chunks.forEach((chunk) => controller.enqueue(chunk));
      controller.close();
    },
  });
}

async function collect(stream: ReadableStream<Uint8Array>) {
  const events = [];
  for await (const event of readEvents(stream)) events.push(event);
  return events;
}

describe("readEvents", () => {
  const text =
    'data: {"type":"delta","text":"Größe"}\n\n: ping\n\ndata: {"type":"delta","text":"2"}\n\n';
  const expected = [
    { type: "delta", text: "Größe" },
    { type: "delta", text: "2" },
  ];

  it("reads several events from one chunk and skips comments", async () => {
    expect(await collect(streamOf(new TextEncoder().encode(text)))).toEqual(expected);
  });

  it("joins events and characters that were cut anywhere", async () => {
    const bytes = Array.from(new TextEncoder().encode(text), (byte) => new Uint8Array([byte]));
    expect(await collect(streamOf(...bytes))).toEqual(expected);
  });
});
