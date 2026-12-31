'use client';
import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { ReviewPanel } from '../../../components/review';
import { WorkspaceUpload } from '../../../components/upload';

const API = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

type Workspace = {
  workspace_id: string;
  title: string;
  thesis: string;
  sections: Array<{
    title: string;
    bullets: Array<{ text: string; citation_key: string }>;
  }>;
  exports: Record<string, string>;
  created_at: string;
};

type Source = {
  source_id: string;
  document_id: string;
  source_type: string;
  url_or_path: string;
  read: boolean;
};

export default function WorkspaceDetailPage({ params }: { params: { id: string } }) {
  const workspace_id = params.id;
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [sources, setSources] = useState<Source[]>([]);
  const [loading, setLoading] = useState(true);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    const load = async () => {
      try {
        const [wRes, sRes] = await Promise.all([
          fetch(`${API}/v1/workspaces/${workspace_id}`),
          fetch(`${API}/v1/workspaces/${workspace_id}/sources`)
        ]);

        if (wRes.ok) setWorkspace(await wRes.json());
        if (sRes.ok) setSources(await sRes.json());
      } catch (e) {
        console.error('Failed to load workspace details', e);
      } finally {
        setLoading(false);
      }
    };
    load();
  }, [workspace_id, version]);

  const reloadWorkspace = async () => {
    const r = await fetch(`${API}/v1/workspaces/${workspace_id}`);
    if (r.ok) setWorkspace(await r.json());
  };

  if (loading) return <p>Loading workspace...</p>;
  if (!workspace) return <p>Workspace not found.</p>;

  return (
    <div className="space-y-8">
      <div className="border-b pb-4">
        <Link href="/workspaces" className="text-sm text-blue-600 hover:underline">← Back to Workspaces</Link>
        <h1 className="text-3xl font-bold mt-2">{workspace.title}</h1>
        <p className="text-gray-600 mt-2 text-lg">{workspace.thesis}</p>
        
        {workspace.exports && Object.keys(workspace.exports).length > 0 && (
          <div className="mt-4 flex gap-3">
            <span className="text-sm font-semibold">Artifacts:</span>
            {Object.entries(workspace.exports).map(([k, v]) => (
              <a 
                key={k} 
                className="text-sm text-blue-600 underline" 
                href={`${API.replace(/\/$/, '')}/exports/${(v as string).split('/').pop()}`} 
                target="_blank"
                rel="noreferrer"
              >
                {k}
              </a>
            ))}
          </div>
        )}
      </div>

      <div className="grid md:grid-cols-3 gap-8">
        <div className="md:col-span-1 space-y-4">
          <h2 className="text-xl font-semibold">Research Sources</h2>
          <div className="space-y-2">
            {sources.length === 0 ? (
              <p className="text-sm text-gray-500">No sources uploaded yet.</p>
            ) : (
              sources.map(s => (
                <div key={s.source_id} className="card p-3 text-sm">
                  <div className="font-medium uppercase text-xs text-gray-400">{s.source_type}</div>
                  <div className="truncate font-mono text-xs mt-1" title={s.url_or_path}>
                    {s.url_or_path.split('/').pop()}
                  </div>
                  {!s.read && <p className="mt-1 text-xs text-red-700">Not read yet: no run has finished with this source.</p>}
                  <div className="mt-2">
                    <Link href={`/documents/${s.document_id}`} className="text-blue-600 hover:underline">
                      View Document →
                    </Link>
                  </div>
                </div>
              ))
            )}
            <div className="mt-4">
               <WorkspaceUpload workspaceId={workspace_id} onDone={() => setVersion(v => v + 1)} />
            </div>
          </div>
        </div>

        <div className="md:col-span-2 space-y-4">
          {sources.length === 0
            ? <p className="text-sm text-gray-500">Upload a source to extract evidence.</p>
            : <ReviewPanel key={version} artifactId={workspace_id} onChange={reloadWorkspace} />}
        </div>
      </div>

      {workspace.sections && workspace.sections.length > 0 && (
        <div className="space-y-4 border-t pt-8">
          <h2 className="text-2xl font-bold">Claims by source</h2>
          <div className="grid gap-6">
            {workspace.sections.map((section, idx) => (
              <div key={idx} className="card p-6">
                <h3 className="text-xl font-semibold mb-3 border-b pb-2">{section.title}</h3>
                <ul className="space-y-3">
                  {section.bullets.map((bullet, bIdx) => (
                    <li key={bIdx} className="flex gap-3 text-gray-800">
                      <span className="text-gray-300 select-none">•</span>
                      <div>
                        {bullet.text}
                        <span className="ml-2 inline-block font-mono text-[10px] text-blue-500 bg-blue-50 px-1 rounded">
                          {bullet.citation_key}
                        </span>
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
