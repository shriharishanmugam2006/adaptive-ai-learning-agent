import { useEffect, useRef } from 'react';
import { Markmap } from 'markmap-view';

export interface MindNode {
  title?: string;
  label?: string;
  topic?: string;
  children?: Array<MindNode | string>;
  subtopics?: Array<MindNode | string>;
}

type TreeNode = { content: string; children: TreeNode[] };

const BRANCH_COLORS = ['#8B5CF6', '#14B8A6', '#F59E0B', '#EC4899', '#3B82F6', '#22C55E'];

// Markmap reads labels as HTML, so AI-generated text must be escaped.
const escapeHtml = (s: string) =>
  s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

function toTree(node: MindNode | string): TreeNode {
  if (typeof node === 'string') return { content: escapeHtml(node), children: [] };
  return {
    content: escapeHtml(node.title || node.label || node.topic || 'Concept'),
    children: (node.children || node.subtopics || []).map(toTree),
  };
}

export function MindMap({ topic, branches }: { topic: string; branches: Array<MindNode | string> }) {
  const svgRef = useRef<SVGSVGElement>(null);
  const mapRef = useRef<Markmap | null>(null);

  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;

    const map = Markmap.create(svg, {
      autoFit: true,
      duration: 300,
      initialExpandLevel: 2, // central topic + main branches
      maxWidth: 180,
      paddingX: 12,
      spacingVertical: 14,
      color: (n) => BRANCH_COLORS[Number(n.state.path.split('.')[1] || 0) % BRANCH_COLORS.length],
    });
    mapRef.current = map;
    map.setData({ content: escapeHtml(topic), children: branches.map(toTree) }).then(() => map.fit());

    // Markmap only toggles from the small circle; also allow tapping the text.
    const onClick = (e: MouseEvent) => {
      const label = (e.target as Element).closest('foreignObject');
      const data = (label?.parentNode as any)?.__data__;
      if (data?.children?.length) map.toggleNode(data);
    };
    svg.addEventListener('click', onClick);

    // Refit when the phone rotates or the window changes size.
    const observer = new ResizeObserver(() => map.fit());
    observer.observe(svg);

    return () => {
      observer.disconnect();
      svg.removeEventListener('click', onClick);
      map.destroy();
      mapRef.current = null;
      svg.innerHTML = '';
    };
  }, [topic, branches]);

  return (
    <div className="panel-surface relative overflow-hidden">
      <button
        type="button"
        onClick={() => mapRef.current?.fit()}
        className="absolute top-2 right-2 px-3 py-1.5 rounded-lg btn-outline text-xs"
      >
        Fit
      </button>
      <svg
        ref={svgRef}
        className="block w-full h-[65vh] min-h-[360px] cursor-grab"
        style={{
          touchAction: 'none',
          '--markmap-text-color': 'var(--text-primary)',
          '--markmap-circle-open-bg': 'var(--text-muted)',
        } as React.CSSProperties}
      />
    </div>
  );
}
