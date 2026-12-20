import React from 'react';

/**
 * Shows a document section the way it reads, not as raw Markdown: list markers become bullets, **bold** is
 * bold, heading hashes are dropped. The quote a requirement came from is highlighted. Text is never changed,
 * only its markup is interpreted, so what you read is still exactly what the document says.
 */
interface Segment { text: string; bold: boolean }
interface Line { indent: number; bullet: string | null; heading: boolean; segments: Segment[]; text: string }

const LIST = /^(\s*)([-*+•]|\d+[.)])\s+(.*)$/;
const HEADING = /^\s*#{1,6}\s+(.*)$/;
const BOLD = /(\*\*|__)(.+?)\1/g;

function parseInline(raw: string): Segment[] {
  const out: Segment[] = [];
  let last = 0;
  for (const m of raw.matchAll(BOLD)) {
    if (m.index! > last) out.push({ text: raw.slice(last, m.index), bold: false });
    out.push({ text: m[2], bold: true });
    last = m.index! + m[0].length;
  }
  if (last < raw.length) out.push({ text: raw.slice(last), bold: false });
  return out.map((s) => ({ ...s, text: s.text.replace(/`/g, '') }));
}

function parse(text: string): Line[] {
  return text.split('\n').map((rawLine) => {
    let body = rawLine;
    let indent = 0;
    let bullet: string | null = null;
    let heading = false;
    const list = LIST.exec(rawLine);
    const head = HEADING.exec(rawLine);
    if (list) {
      indent = Math.min(3, Math.floor(list[1].replace(/\t/g, '  ').length / 2));
      bullet = /\d/.test(list[2]) ? list[2] : '•';
      body = list[3];
    } else if (head) {
      heading = true;
      body = head[1];
    }
    const segments = parseInline(body);
    return { indent, bullet, heading, segments, text: segments.map((s) => s.text).join('') };
  });
}

/** Find the quote in the displayed text (case-insensitive, Markdown already removed). Returns [start, end). */
function locate(lines: Line[], needle?: string | null): [number, number] | null {
  if (!needle) return null;
  const clean = needle.replace(/(\*\*|__|`)/g, '').replace(/\s+/g, ' ').trim().toLowerCase();
  if (clean.length < 4) return null;
  const full = lines.map((l) => l.text).join('\n').toLowerCase().replace(/[ \t]+/g, ' ');
  const head = clean.slice(0, 60);
  const idx = full.indexOf(head);
  if (idx < 0) return null;
  return [idx, Math.min(full.length, idx + clean.length)];
}

export const SourceText: React.FC<{ text: string; highlight?: string | null }> = ({ text, highlight }) => {
  // Collapse runs of spaces per line so offsets match the normalised search text.
  const lines = parse(text).map((l) => {
    const segments = l.segments.map((s) => ({ ...s, text: s.text.replace(/[ \t]+/g, ' ') }));
    return { ...l, segments, text: segments.map((s) => s.text).join('') };
  });
  const range = locate(lines, highlight);

  let offset = 0;
  return (
    <div className="space-y-1 text-xs text-slate-700 leading-relaxed">
      {lines.map((line, i) => {
        const start = offset;
        offset += line.text.length + 1;
        if (!line.text.trim()) return <div key={i} className="h-1" />;
        let pos = start;
        const parts = line.segments.flatMap((seg, j) => {
          const segStart = pos;
          pos += seg.text.length;
          const cls = seg.bold ? 'font-semibold text-slate-900' : undefined;
          if (!range || range[1] <= segStart || range[0] >= pos) return [<span key={j} className={cls}>{seg.text}</span>];
          const a = Math.max(0, range[0] - segStart);
          const b = Math.min(seg.text.length, range[1] - segStart);
          return [
            <span key={`${j}a`} className={cls}>{seg.text.slice(0, a)}</span>,
            <mark key={`${j}m`} className={`bg-yellow-200 rounded px-0.5 ${cls || ''}`}>{seg.text.slice(a, b)}</mark>,
            <span key={`${j}b`} className={cls}>{seg.text.slice(b)}</span>,
          ];
        });
        if (line.heading) return <div key={i} className="font-semibold text-slate-900 pt-1">{parts}</div>;
        if (line.bullet) {
          return (
            <div key={i} className="flex gap-1.5" style={{ paddingLeft: `${line.indent * 14}px` }}>
              <span className="text-slate-400 shrink-0 select-none">{line.bullet}</span>
              <span>{parts}</span>
            </div>
          );
        }
        return <p key={i}>{parts}</p>;
      })}
    </div>
  );
};
