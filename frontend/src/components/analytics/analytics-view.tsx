"use client";

import { useState } from "react";

import { Page } from "@/components/layout/page";
import { EmptyState, ErrorState, SkeletonRows } from "@/components/ui/feedback";
import { Select } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { formatCost, formatDuration, formatNumber, formatShare } from "@/lib/format";
import { useAnalytics, useMe } from "@/lib/queries";
import type { Analytics } from "@/lib/types";

import { type Column, ColumnChart } from "./column-chart";

const FAILURE_LABELS: Record<string, string> = {
  encrypted: "Password protected",
  file_missing: "Original file missing",
  internal_error: "Repeated processing errors",
  no_text: "No text found",
  not_configured: "Embedding model not set up",
  timeout: "Took too long",
  too_many_pages: "Too many pages",
  too_much_text: "Too much text",
  unreadable: "Damaged file",
};

const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });

/** One column for each day, including days without questions, so that time stays to scale. */
export function toColumns(data: Analytics, today = new Date()): Column[] {
  const byDay = new Map(data.daily.map((day) => [day.day, day]));
  const columns: Column[] = [];
  const cursor = new Date(data.since);
  while (cursor <= today) {
    const key = cursor.toISOString().slice(0, 10);
    const day = byDay.get(key);
    columns.push({
      key,
      label: DAY.format(cursor),
      values: {
        questions: day?.questions ?? 0,
        retrieval: day?.average_retrieval_ms ?? 0,
        generation: day?.average_generation_ms ?? 0,
      },
    });
    cursor.setUTCDate(cursor.getUTCDate() + 1);
  }
  return columns;
}

export function AnalyticsView() {
  const { role } = useMe();
  if (role !== "admin") {
    return <EmptyState title="Only admins can see analytics">Ask an admin for access.</EmptyState>;
  }
  return <AdminAnalytics />;
}

function AdminAnalytics() {
  const [days, setDays] = useState(30);
  const { data, error, refetch } = useAnalytics(days);
  return (
    <Page
      title="Analytics"
      description="Usage of your whole organisation. Questions are counted, and their text is never shown here."
      actions={
        <Select
          aria-label="Period"
          value={days}
          onChange={(event) => setDays(Number(event.target.value))}
          className="w-auto"
        >
          <option value={7}>Last 7 days</option>
          <option value={30}>Last 30 days</option>
          <option value={90}>Last 90 days</option>
        </Select>
      }
    >
      {error ? (
        <ErrorState error={error} onRetry={() => void refetch()} />
      ) : data ? (
        <Report data={data} />
      ) : (
        <SkeletonRows rows={8} />
      )}
    </Page>
  );
}

function Report({ data }: { data: Analytics }) {
  const { queries, documents, jobs } = data;
  const totalDocuments = Object.values(documents).reduce((sum, count) => sum + count, 0);
  const tokens = queries.input_tokens + queries.output_tokens + queries.embedding_tokens;
  const columns = toColumns(data);

  return (
    <div className="space-y-6">
      <div className="grid gap-6 lg:grid-cols-3">
        <Figures
          title="Questions"
          headline={formatNumber(queries.questions)}
          rows={[
            ["Found relevant passages", formatShare(queries.retrieved, queries.questions)],
            ["Answered with a source", formatShare(queries.answered, queries.questions)],
            ["Failed or stopped", formatNumber(queries.failed)],
          ]}
        />
        <Figures
          title="Average response time"
          headline={formatDuration(queries.average_total_ms)}
          rows={[
            ["Searching", formatDuration(queries.average_retrieval_ms)],
            ["Writing", formatDuration(queries.average_generation_ms)],
            ["Slowest 5% take over", formatDuration(queries.p95_total_ms)],
          ]}
        />
        <Figures
          title="Estimated API cost"
          headline={formatCost(queries.cost_usd)}
          rows={[
            ["Tokens in total", formatNumber(tokens)],
            ["Read by the model", formatNumber(queries.input_tokens)],
            ["Written by the model", formatNumber(queries.output_tokens)],
          ]}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Panel title="Questions per day">
          <div className="p-5">
            {queries.questions ? (
              <ColumnChart
                title="Questions per day"
                series={[{ key: "questions", label: "Questions", color: "bg-series-1" }]}
                columns={columns}
                format={formatNumber}
              />
            ) : (
              <EmptyState title="No questions in this period" />
            )}
          </div>
        </Panel>
        <Panel title="Average response time per day">
          <div className="p-5">
            {queries.questions ? (
              <ColumnChart
                title="Average response time per day"
                series={[
                  { key: "retrieval", label: "Searching", color: "bg-series-1" },
                  { key: "generation", label: "Writing", color: "bg-series-2" },
                ]}
                columns={columns}
                format={formatDuration}
              />
            ) : (
              <EmptyState title="No questions in this period" />
            )}
          </div>
        </Panel>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Panel title="Documents" description="All documents, whatever the period">
          <FigureList
            rows={[
              ["In total", formatNumber(totalDocuments)],
              ["Indexed", formatNumber(documents.indexed)],
              ["In progress", formatNumber(documents.uploaded + documents.processing)],
              ["Failed", formatNumber(documents.failed)],
            ]}
          />
        </Panel>
        <Panel title="Indexing runs" description="Uploads and re-indexing in this period">
          <FigureList
            rows={[
              ["Succeeded", formatNumber(jobs.succeeded)],
              ["Failed", formatNumber(jobs.failed)],
              ...Object.entries(data.failures).map(([code, count]): [string, string] => [
                `Failed: ${FAILURE_LABELS[code] ?? "Other reason"}`,
                formatNumber(count),
              ]),
              ["Waiting or running", formatNumber(jobs.queued + jobs.running)],
            ]}
          />
        </Panel>
      </div>
    </div>
  );
}

function Figures({
  title,
  headline,
  rows,
}: {
  title: string;
  headline: string;
  rows: [string, string][];
}) {
  return (
    <Panel>
      <div className="px-5 pt-5">
        <h2 className="text-sm text-muted">{title}</h2>
        <p className="mt-1 text-4xl font-semibold">{headline}</p>
      </div>
      <FigureList rows={rows} />
    </Panel>
  );
}

function FigureList({ rows }: { rows: [string, string][] }) {
  return (
    <dl className="space-y-2 p-5 text-sm">
      {rows.map(([label, value]) => (
        <div key={label} className="flex justify-between gap-4">
          <dt className="text-muted">{label}</dt>
          <dd className="font-medium tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
