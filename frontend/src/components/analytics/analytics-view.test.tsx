import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Analytics } from "@/lib/types";
import { makeMe } from "@/test/data";
import { renderApp } from "@/test/render";
import { stubServer } from "@/test/server";

import { AnalyticsView, toColumns } from "./analytics-view";
import { niceCeiling } from "./column-chart";

const DATA: Analytics = {
  since: new Date(Date.now() - 2 * 86_400_000).toISOString(),
  documents: { uploaded: 0, processing: 1, indexed: 5, failed: 2 },
  jobs: { queued: 0, running: 1, succeeded: 5, failed: 2, superseded: 0 },
  failures: { no_text: 2 },
  queries: {
    questions: 8,
    retrieved: 6,
    answered: 4,
    failed: 1,
    average_total_ms: 1500,
    p95_total_ms: 3000,
    average_retrieval_ms: 100,
    average_generation_ms: 1400,
    input_tokens: 9000,
    output_tokens: 1000,
    embedding_tokens: 0,
    cost_usd: "0.014",
  },
  daily: [
    {
      day: new Date().toISOString().slice(0, 10),
      questions: 8,
      average_retrieval_ms: 100,
      average_generation_ms: 1400,
      tokens: 10000,
      cost_usd: "0.014",
    },
  ],
};

describe("analytics", () => {
  it("shows the figures the server reports", async () => {
    stubServer({ "GET /analytics": DATA });
    renderApp(<AnalyticsView />, makeMe());
    const value = async (label: string) =>
      (await screen.findByText(label)).nextElementSibling?.textContent;
    expect(await value("Found relevant passages")).toBe("75%");
    expect(await value("Answered with a source")).toBe("50%");
    expect(await value("In total")).toBe("8");
    expect(await value("Failed: No text found")).toBe("2");
    const chart = screen.getByRole("figure", { name: "Questions per day" });
    expect(within(chart).getAllByRole("row", { hidden: true })).toHaveLength(4);
  });

  it("asks the server for nothing unless the person is an admin", () => {
    const requests = stubServer({});
    renderApp(<AnalyticsView />, makeMe("editor"));
    expect(screen.getByText("Only admins can see analytics")).toBeVisible();
    expect(requests).toEqual([]);
  });

  it("keeps days without questions in the chart", () => {
    const columns = toColumns(
      { ...DATA, since: "2026-01-01T09:00:00Z", daily: [] },
      new Date("2026-01-04T12:00:00Z"),
    );
    expect(columns.map(({ label }) => label)).toEqual(["1 Jan", "2 Jan", "3 Jan", "4 Jan"]);
  });

  it.each([
    [0, 4],
    [5, 6],
    [11, 20],
    [100, 100],
    [830, 1000],
  ])("rounds the axis for %i up to %i", (value, top) => expect(niceCeiling(value)).toBe(top));
});
