"use client";

import React from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

/**
 * Normalize minor LLM Markdown quirks so raw '*', '**', '***', or broken tables
 * never appear as literal text inside AI copilot bubbles.
 */
function sanitizeMarkdown(raw: string): string {
  const normalized = (raw || "")
    .replace(/\r\n/g, "\n")
    .replace(/[\u202f\u00a0]/g, " ")
    // Collapse ***emphasis*** into **emphasis**, then drop any stray *** sequences
    .replace(/\*{3,}([^\n*]+?)\*{3,}/g, "**$1**")
    .replace(/\*{3,}/g, "");

  const lines = normalized.split("\n");
  const cleanedLines = lines.map((line) => {
    const trimmed = line.trim();
    // Clean redundant bold/italic markers inside GFM table cells
    if (trimmed.startsWith("|") && trimmed.endsWith("|")) {
      if (/^\|[\s:-]+(?:\|[\s:-]+)+\|?$/.test(trimmed)) {
        return trimmed;
      }
      return trimmed.replace(/\*\*/g, "").replace(/(?<!\*)\*(?!\*)/g, "");
    }

    // Standardize bullet '*' prefix to '-' so stray inline '*' can be stripped safely
    let out = line.replace(/^(\s*)\*\s+/g, "$1- ");

    // Remove stray single '*' tokens while keeping balanced **bold** pairs
    out = out.replace(/(?<!\*)\*(?!\*)/g, "");

    // If a line has an odd count of '**', strip '**' so raw asterisks do not leak
    const boldTokens = out.match(/\*\*/g);
    if (boldTokens && boldTokens.length % 2 !== 0) {
      out = out.replace(/\*\*/g, "");
    }
    return out;
  });

  return cleanedLines.join("\n").trim();
}

export function MarkdownMessage({ content }: { content: string }) {
  const clean = sanitizeMarkdown(content);

  return (
    <div className="space-y-1.5 text-[13px] leading-relaxed text-stone-700 break-words">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          h1: ({ children }) => (
            <h3 className="text-xs font-semibold text-stone-900 mt-2 mb-1">
              {children}
            </h3>
          ),
          h2: ({ children }) => (
            <h3 className="text-xs font-semibold text-stone-900 mt-2 mb-1">
              {children}
            </h3>
          ),
          h3: ({ children }) => (
            <h4 className="text-xs font-semibold text-stone-900 mt-2 mb-1">
              {children}
            </h4>
          ),
          p: ({ children }) => (
            <p className="text-[13px] leading-relaxed text-stone-700 [&:not(:last-child)]:mb-1.5">
              {children}
            </p>
          ),
          ul: ({ children }) => (
            <ul className="my-1.5 space-y-1 pl-4 list-disc text-[13px] text-stone-700">
              {children}
            </ul>
          ),
          ol: ({ children }) => (
            <ol className="my-1.5 space-y-1 pl-4 list-decimal text-[13px] text-stone-700">
              {children}
            </ol>
          ),
          li: ({ children }) => <li className="leading-relaxed">{children}</li>,
          strong: ({ children }) => (
            <strong className="font-semibold text-stone-900">{children}</strong>
          ),
          code: ({ children, className }) => {
            const isBlock = Boolean(className?.includes("language-"));
            if (isBlock) {
              return (
                <code className="block rounded-lg bg-stone-100 p-2 font-mono text-[11px] text-slate-800 overflow-x-auto">
                  {children}
                </code>
              );
            }
            return (
              <code className="rounded bg-stone-100 px-1 py-0.5 font-mono text-[11px] text-slate-800">
                {children}
              </code>
            );
          },
          table: ({ children }) => (
            <div className="my-2 overflow-x-auto rounded-lg border border-stone-200 bg-white">
              <table className="w-full border-collapse text-left text-xs">
                {children}
              </table>
            </div>
          ),
          thead: ({ children }) => (
            <thead className="bg-stone-50 border-b border-stone-200">
              {children}
            </thead>
          ),
          tbody: ({ children }) => (
            <tbody className="divide-y divide-stone-100">{children}</tbody>
          ),
          tr: ({ children }) => (
            <tr className="hover:bg-stone-50/60">{children}</tr>
          ),
          th: ({ children }) => (
            <th className="px-2.5 py-1.5 text-[11px] font-semibold uppercase tracking-wide text-stone-600 whitespace-nowrap">
              {children}
            </th>
          ),
          td: ({ children }) => (
            <td className="px-2.5 py-1.5 text-xs text-stone-700 tabular-nums align-top">
              {children}
            </td>
          ),
        }}
      >
        {clean}
      </ReactMarkdown>
    </div>
  );
}
