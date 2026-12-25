'use client';
import React, { useEffect, useState } from 'react';
import Link from 'next/link';

const API = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

type Document = {
  document_id: string;
  source_type: string;
  url_or_path: string;
  language: string;
  raw_text?: string;
  created_at: string;
};

type Chunk = {
  chunk_id: string;
  text: string;
  order: number;
};

export default function DocumentDetailPage({ params }: { params: { id: string } }) {
  const document_id = params.id;
  const [doc, setDoc] = useState<Document | null>(null);
  const [chunks, setChunks] = useState<Chunk[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const load = async () => {
      try {
        const [dRes, cRes] = await Promise.all([
          fetch(`${API}/v1/documents/${document_id}`),
          fetch(`${API}/v1/documents/${document_id}/chunks`)
        ]);

        if (dRes.ok) setDoc(await dRes.json());
        if (cRes.ok) setChunks(await cRes.json());
      } catch (e) {
        console.error('Failed to load document details', e);
      } finally {
        setLoading(false);
      }
    };
    load();
  }, [document_id]);

  if (loading) return <p>Loading document...</p>;
  if (!doc) return <p>Document not found.</p>;

  return (
    <div className="space-y-8">
      <div className="border-b pb-4">
        <button onClick={() => window.history.back()} className="text-sm text-blue-600 hover:underline">← Back</button>
        <h1 className="text-2xl font-bold mt-2 truncate" title={doc.url_or_path}>
          {doc.url_or_path.split('/').pop()}
        </h1>
        <div className="flex gap-4 mt-2 text-sm text-gray-500">
          <span>Type: <span className="font-semibold uppercase">{doc.source_type}</span></span>
          <span>Language: <span className="font-semibold uppercase">{doc.language}</span></span>
          <span>ID: <span className="font-mono">{doc.document_id}</span></span>
        </div>
      </div>

      <div className="grid md:grid-cols-2 gap-8">
        <div className="space-y-4">
          <h2 className="text-xl font-semibold">Normalized Text Preview</h2>
          <div className="card bg-gray-50 max-h-[600px] overflow-y-auto whitespace-pre-wrap text-sm font-serif p-6 leading-relaxed">
            {doc.raw_text || <span className="text-gray-400 italic">No raw text stored for this document.</span>}
          </div>
        </div>

        <div className="space-y-4">
          <h2 className="text-xl font-semibold">Chunks & Evidence</h2>
          <div className="space-y-3 max-h-[600px] overflow-y-auto pr-2">
            {chunks.length === 0 ? (
              <p className="text-sm text-gray-500 italic">No chunks found. Pipeline may still be running.</p>
            ) : (
              chunks.map(c => (
                <div key={c.chunk_id} className="card p-4 text-sm relative border-l-4 border-l-blue-400">
                  <div className="absolute top-2 right-3 text-[10px] font-mono text-gray-300">#{c.order}</div>
                  <div className="text-gray-700 leading-snug">
                    {c.text}
                  </div>
                  <div className="mt-2 text-[10px] font-mono text-gray-400">CHUNK_ID: {c.chunk_id}</div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
