import React from 'react';

/** Removes inline "[Source: file]" tags; the Sources line under the answer already lists them. */
export function stripCitations(text: string): string {
  return text.replace(/[ \t]*\[Source:[^\]]*\]/g, '');
}

function inline(text: string): React.ReactNode[] {
  return text.split(/(`[^`]+`|\*\*.+?\*\*|\*[^*\s](?:[^*]*[^*\s])?\*)/g).map((part, i) => {
    if (part.length > 4 && part.startsWith('**') && part.endsWith('**')) {
      return <strong key={i}>{part.slice(2, -2)}</strong>;
    }
    if (part.length > 2 && part.startsWith('*') && !part.startsWith('**') && part.endsWith('*')) {
      return <em key={i}>{part.slice(1, -1)}</em>;
    }
    if (part.length > 2 && part.startsWith('`') && part.endsWith('`')) {
      return <code key={i} className="font-mono text-[0.92em]">{part.slice(1, -1)}</code>;
    }
    return <React.Fragment key={i}>{part}</React.Fragment>;
  });
}

/** Small renderer for the Markdown the chat model usually returns. */
export function ChatMarkdown({ text }: { text: string }) {
  const out: React.ReactNode[] = [];
  let code: string[] | null = null;

  const pushCode = () => {
    out.push(
      <pre key={out.length} className="my-2 p-2 rounded-lg overflow-x-auto text-xs border" style={{ borderColor: 'var(--border-color)' }}>
        <code>{(code || []).join('\n')}</code>
      </pre>,
    );
    code = null;
  };

  text.split('\n').forEach((line) => {
    if (line.trim().startsWith('```')) {
      if (code) pushCode();
      else code = [];
      return;
    }
    if (code) {
      code.push(line);
      return;
    }
    const heading = line.match(/^\s*#{1,6}\s+(.*)$/);
    const item = line.match(/^(\s*)([*+-]|\d+\.)\s+(.*)$/);
    const key = out.length;
    if (heading) {
      out.push(<div key={key} className="font-bold mt-2">{inline(heading[1])}</div>);
    } else if (item) {
      out.push(
        <div key={key} className="flex gap-2" style={{ paddingLeft: item[1].length >= 2 ? 16 : 0 }}>
          <span className="shrink-0">{/\d/.test(item[2]) ? item[2] : '•'}</span>
          <span className="min-w-0">{inline(item[3])}</span>
        </div>,
      );
    } else if (!line.trim()) {
      out.push(<div key={key} className="h-2" />);
    } else {
      out.push(<div key={key}>{inline(line)}</div>);
    }
  });
  if (code) pushCode();

  return <div className="[overflow-wrap:anywhere]">{out}</div>;
}
