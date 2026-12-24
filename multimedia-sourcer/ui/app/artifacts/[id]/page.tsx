'use client';
import React, { useEffect, useState, use } from 'react';
import Link from 'next/link';

const API = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

type Artifact = {
  artifact_id: string;
  title: string;
  thesis: string;
  sections: Array<{
    title: string;
    bullets: Array<{ text: string; citation_key: string }>;
  }>;
  exports: Record<string, string>;
  created_at: string;
};

export default function ArtifactDetailPage({ params }: { params: { id: string } }) {
  const artifact_id = params.id;
  const [artifact, setArtifact] = useState<Artifact | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const load = async () => {
      try {
        const r = await fetch(`${API}/v1/artifacts/${artifact_id}`);
        if (r.ok) {
          setArtifact(await r.json());
        }
      } catch (e) {
        console.error('Failed to load artifact details', e);
      } finally {
        setLoading(false);
      }
    };
    load();
  }, [artifact_id]);

  if (loading) return <div className="container py-12 text-center">Loading artifact report...</div>;
  if (!artifact) return <div className="container py-12 text-center text-red-600">Artifact not found.</div>;

  return (
    <div className="max-w-4xl mx-auto py-8 space-y-10">
      <div className="flex justify-between items-center border-b pb-6">
        <div>
          <h1 className="text-4xl font-extrabold tracking-tight text-gray-900">{artifact.title}</h1>
          <p className="mt-2 text-lg text-gray-500">{artifact.thesis}</p>
          <div className="mt-4 flex gap-4 text-xs font-mono text-gray-400">
            <span>ID: {artifact.artifact_id}</span>
            <span>Generated: {new Date(artifact.created_at).toLocaleString()}</span>
          </div>
        </div>
        <div className="flex flex-col gap-2">
            <Link href={`/workspaces/${artifact.artifact_id}`} className="text-xs text-center border px-3 py-1 rounded hover:bg-gray-50">
                View Workspace
            </Link>
        </div>
      </div>

      <div className="space-y-4">
        <h2 className="text-sm font-bold uppercase tracking-widest text-gray-400">Downloads & Artifacts</h2>
        <div className="flex flex-wrap gap-3">
          {Object.entries(artifact.exports || {}).map(([k, v]) => (
            <a 
              key={k} 
              className="flex items-center gap-2 px-4 py-2 bg-white border border-gray-200 rounded-lg shadow-sm hover:shadow-md hover:border-blue-300 transition-all text-sm font-medium text-gray-700"
              href={`${API.replace(/\/$/, '')}/exports/${(v as string).split('/').pop()}`} 
              target="_blank"
              rel="noreferrer"
            >
              <span className="uppercase text-blue-600 font-bold">{k}</span>
              <span className="text-gray-300">|</span>
              <span>Download</span>
            </a>
          ))}
        </div>
      </div>

      <div className="space-y-8">
        <h2 className="text-sm font-bold uppercase tracking-widest text-gray-400">Research Brief</h2>
        {artifact.sections && artifact.sections.length > 0 ? (
          artifact.sections.map((section, idx) => (
            <section key={idx} className="prose prose-blue max-w-none">
              <h3 className="text-2xl font-bold text-gray-900 border-l-4 border-blue-500 pl-4 mb-4">
                {section.title}
              </h3>
              <ul className="space-y-4 list-none pl-0">
                {section.bullets.map((bullet, bIdx) => (
                  <li key={bIdx} className="flex gap-4">
                    <span className="text-blue-500 font-bold mt-1">▸</span>
                    <div>
                      <p className="text-gray-800 leading-relaxed">
                        {bullet.text}
                      </p>
                      <div className="mt-1">
                        <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-gray-100 text-gray-600 font-mono">
                          {bullet.citation_key}
                        </span>
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          ))
        ) : (
          <div className="card p-12 text-center text-gray-400 italic">
            No research sections available for this artifact.
          </div>
        )}
      </div>

      <footer className="border-t pt-12 text-center text-gray-400 text-xs">
        Governed Research Ops Agent • Evidence-First Analysis
      </footer>
    </div>
  );
}
