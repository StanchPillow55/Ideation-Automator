'use client';
import React, { useCallback, useEffect, useState } from 'react';
import { Button } from './ui/button';
import { Input } from './ui/input';

const API = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

type Decision = 'approved' | 'rejected';
type Claim = {
  claim_id: string;
  text: string;
  quote: string;
  strength: number;
  citation_key: string;
  citation_verified: boolean;
  decision: Decision | 'pending';
};
type Review = {
  state: string;
  reviewer: string | null;
  claims: Claim[];
  contradictions: Array<{ claim_a: string; claim_b: string; explanation: string; method: string }>;
  source_notes: Array<{ document_id: string; source: string; note: string; unfinished?: boolean }>;
};

/** Review gate: every claim needs a decision before the final brief can be generated. */
export function ReviewPanel({ artifactId, onChange }: { artifactId: string; onChange?: () => void }) {
  const [review, setReview] = useState<Review | null>(null);
  const [reviewer, setReviewer] = useState('');
  const [message, setMessage] = useState('Loading review...');
  const url = `${API}/v1/artifacts/${artifactId}/review`;

  const load = useCallback(async () => {
    try {
      const r = await fetch(url);
      const data = await r.json();
      if (r.ok) setReview(data);
      setMessage(r.ok ? '' : data.detail);
    } catch {
      setMessage('The API could not be reached.');
    }
  }, [url]);

  useEffect(() => { load(); }, [load]);

  const post = async (path: string, body: unknown) => {
    try {
      const r = await fetch(url + path, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const data = await r.json();
      if (r.ok) setReview(data);
      setMessage(r.ok ? '' : typeof data.detail === 'string' ? data.detail : 'The request was refused.');
      if (r.ok) onChange?.();
    } catch {
      setMessage('The API could not be reached.');
    }
  };

  if (!review) return <p className="text-sm text-gray-500">{message}</p>;
  const pending = review.claims.filter(c => c.decision === 'pending');
  const textOf = (id: string) => review.claims.find(c => c.claim_id === id)?.text;

  return (
    <div className="space-y-4">
      <h2 className="text-xl font-semibold">Evidence review: {review.state}{review.reviewer ? ` by ${review.reviewer}` : ''}</h2>

      {review.contradictions.map((x, i) => (
        <div key={i} className="card text-sm">
          <div className="font-semibold">Possible contradiction ({x.method}): {x.explanation}</div>
          <ul className="list-disc pl-5 mt-1"><li>{textOf(x.claim_a)}</li><li>{textOf(x.claim_b)}</li></ul>
        </div>
      ))}

      {review.source_notes.map(n => (
        <div key={n.document_id} className="card text-sm">
          <div className="font-semibold">{n.unfinished ? 'Not read yet:' : 'Text missing from'} {n.source}</div>
          <p className="mt-1">{n.note}</p>
        </div>
      ))}

      {review.claims.length === 0 && <p className="text-sm text-gray-500">No claims were extracted.</p>}
      {review.claims.map(c => (
        <div key={c.claim_id} className="card">
          <p className="font-medium">{c.text}</p>
          {c.quote !== c.text && <p className="text-sm text-gray-600">Source: “{c.quote}”</p>}
          <div className="mt-2 flex flex-wrap items-center gap-3 text-xs">
            <span className="font-mono">{c.citation_key}</span>
            <span>Citation {c.citation_verified ? 'matches source' : 'does NOT match source'}</span>
            <span>Strength {Math.round(c.strength * 100)}%</span>
            <span className="font-semibold">{c.decision}</span>
            {(['approved', 'rejected'] as Decision[]).map(d => (
              <button key={d} className="border rounded px-2 py-1" disabled={c.decision === d}
                onClick={() => post('/claims', { decisions: { [c.claim_id]: d } })}>
                {d === 'approved' ? 'Approve' : 'Reject'}
              </button>
            ))}
          </div>
        </div>
      ))}

      <div className="card space-y-3">
        <label className="block text-sm">Reviewer name
          <Input value={reviewer} onChange={e => setReviewer(e.target.value)} />
        </label>
        <div className="flex flex-wrap gap-3">
          {pending.length > 0 && (
            <button className="border rounded px-3 py-2 text-sm"
              onClick={() => post('/claims', { decisions: Object.fromEntries(pending.map(c => [c.claim_id, 'approved'])) })}>
              Approve the {pending.length} undecided claims
            </button>
          )}
          <Button disabled={!reviewer || pending.length > 0} onClick={() => post('', { decision: 'approved', reviewer })}>
            Approve evidence and write brief
          </Button>
          <button className="border rounded px-3 py-2 text-sm" disabled={!reviewer}
            onClick={() => post('', { decision: 'rejected', reviewer })}>
            Reject evidence
          </button>
        </div>
        {message && <p role="alert" className="text-sm text-red-700">{message}</p>}
      </div>
    </div>
  );
}
