import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { AskEvent } from "@/lib/types";
import { makeAnswer, makeCollection, makeMe, makeQuestion, makeSource } from "@/test/data";
import { navigation } from "@/test/navigation";
import { renderApp } from "@/test/render";
import { apiError, stubServer } from "@/test/server";

import { Chat } from "./chat";

/** An answer whose events the test sends one at a time. */
function openStream() {
  let controller!: ReadableStreamDefaultController<Uint8Array>;
  const stream = new ReadableStream<Uint8Array>({ start: (value) => void (controller = value) });
  return {
    response: new Response(stream),
    send: (event: AskEvent) =>
      act(async () => {
        controller.enqueue(new TextEncoder().encode(`data: ${JSON.stringify(event)}\n\n`));
      }),
    close: () => act(async () => controller.close()),
  };
}

const conversation = (...messages: object[]) => ({ id: "conv-1", title: "Leave", messages });
const routes = { "GET /collections": [makeCollection()], "GET /suggested-questions": [] };

describe("asking", () => {
  it("shows the answer while it arrives, then opens the stored conversation", async () => {
    const stream = openStream();
    const requests = stubServer({
      ...routes,
      "POST /ask": () => stream.response,
      "GET /conversations/conv-1": conversation(makeQuestion("How much leave?"), makeAnswer()),
    });
    const { user } = renderApp(<Chat />, makeMe());
    await user.type(screen.getByLabelText("Your question"), "How much leave?{Enter}");
    expect(await screen.findByText("Searching your documents")).toBeVisible();
    expect(requests.find(({ route }) => route === "POST /ask")?.body).toEqual({
      question: "How much leave?",
    });

    await stream.send({ type: "started", conversation_id: "conv-1", title: "Leave" });
    await stream.send({ type: "sources", sources: [makeSource()] });
    expect(await screen.findByText("Reading 1 passage")).toBeVisible();
    await stream.send({ type: "delta", text: "You get 27 " });
    await stream.send({ type: "delta", text: "days." });
    expect(await screen.findByText("You get 27 days.")).toBeVisible();

    await stream.close();
    await waitFor(() =>
      expect(navigation.router.replace).toHaveBeenCalledWith("/assistant/conv-1"),
    );
  });

  it("asks a follow-up inside the open conversation", async () => {
    const stream = openStream();
    const requests = stubServer({
      ...routes,
      "POST /ask": () => stream.response,
      "GET /conversations/conv-1": conversation(makeQuestion("How much leave?"), makeAnswer()),
    });
    const { user } = renderApp(<Chat conversationId="conv-1" />, makeMe());
    await screen.findByRole("article", { name: "Answer" });
    await user.type(screen.getByLabelText("Your question"), "And unused days?{Enter}");
    await waitFor(() =>
      expect(requests.find(({ route }) => route === "POST /ask")?.body).toMatchObject({
        conversation_id: "conv-1",
      }),
    );
    await stream.close();
  });

  it("can be stopped", async () => {
    const stream = openStream();
    stubServer({ ...routes, "POST /ask": () => stream.response });
    const { user } = renderApp(<Chat />, makeMe());
    await user.type(screen.getByLabelText("Your question"), "How much leave?{Enter}");
    await user.click(await screen.findByRole("button", { name: "Stop" }));
    expect(screen.queryByText("Searching your documents")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ask" })).toBeInTheDocument();
  });

  it("explains a failure and lets the person ask again", async () => {
    let attempts = 0;
    stubServer({
      ...routes,
      "POST /ask": () => {
        attempts += 1;
        return apiError(503, "llm_not_configured", "OPENAI_API_KEY is not set.");
      },
    });
    const { user } = renderApp(<Chat />, makeMe());
    await user.type(screen.getByLabelText("Your question"), "How much leave?{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("OPENAI_API_KEY is not set.");
    await user.click(screen.getByRole("button", { name: "Ask again" }));
    await waitFor(() => expect(attempts).toBe(2));
  });

  it("asks a suggested question", async () => {
    const requests = stubServer({
      ...routes,
      "GET /suggested-questions": ["What changed?"],
      "POST /ask": () => apiError(429, "rate_limited", "Too many questions."),
    });
    const { user } = renderApp(<Chat />, makeMe());
    await user.click(await screen.findByRole("button", { name: "What changed?" }));
    expect(requests.at(-1)).toEqual({ route: "POST /ask", body: { question: "What changed?" } });
  });
});

describe("citations", () => {
  async function open(answer = makeAnswer()) {
    stubServer({
      ...routes,
      "GET /conversations/conv-1": conversation(makeQuestion("How much leave?"), answer),
    });
    return renderApp(<Chat conversationId="conv-1" />, makeMe());
  }

  it("opens the passage with the cited words marked", async () => {
    const { user } = await open();
    await user.click(await screen.findByRole("button", { name: "Source 1: Leave policy" }));
    const panel = within(await screen.findByRole("complementary", { name: "Source" }));
    expect(panel.getByText("Page 2")).toBeVisible();
    expect(panel.getByText("Leave is 27 days.").tagName).toBe("MARK");
    expect(panel.getByRole("link", { name: "Show in document" })).toHaveAttribute(
      "href",
      "/documents/doc-1?passage=chunk-1",
    );
    expect(panel.getByRole("link", { name: "Original" })).toHaveAttribute(
      "href",
      "/api/v1/documents/doc-1/file?inline=true#page=2",
    );
    await user.click(panel.getByRole("button", { name: "Close source" }));
    expect(screen.queryByRole("complementary")).not.toBeInTheDocument();
  });

  it("does not turn an unknown number into a citation", async () => {
    await open(makeAnswer({ content: "Twenty-seven days [1], says [7]." }));
    await screen.findByRole("article");
    expect(screen.getAllByRole("button", { name: /^Source/ })).toHaveLength(1);
    expect(screen.getByText(/says \[7\]/)).toBeVisible();
  });

  it("warns about a weak match", async () => {
    await open(makeAnswer({ sources: [makeSource({ support: 0.1 })] }));
    expect(await screen.findByText("Weak match. Check the passage.")).toBeVisible();
  });

  it("warns when an answer cites nothing", async () => {
    await open(makeAnswer({ content: "Maybe.", status: "unsupported", sources: [] }));
    expect(await screen.findByText(/cites no passage/)).toBeVisible();
  });

  it("shows no citations for an answer that is withheld", async () => {
    await open(makeAnswer({ withheld: true, content: "You can no longer read its sources." }));
    expect(await screen.findByText("You can no longer read its sources.")).toBeVisible();
    expect(screen.queryByRole("article")).not.toBeInTheDocument();
  });

  it("renders model output as text, never as markup or remote content", async () => {
    await open(
      makeAnswer({
        content: '<img src="https://evil.example/x"> ![x](https://evil.example/y) <b>ok</b> [1]',
      }),
    );
    const answer = await screen.findByRole("article");
    expect(answer.querySelector("img, b, script")).toBeNull();
  });
});
