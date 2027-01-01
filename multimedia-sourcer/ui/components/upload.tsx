'use client';
import React, { useState } from 'react';
import { Button } from './ui/button';

const API = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

/** Upload one source to a workspace, then follow the pipeline run it starts. */
export function WorkspaceUpload({ workspaceId, onDone }: { workspaceId: string; onDone: () => void }) {
  const [kind, setKind] = useState('markdown');
  const [status, setStatus] = useState('');

  const submit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const formEl = e.currentTarget;
    setStatus('Uploading...');
    try {
      const r = await fetch(`${API}/v1/workspaces/${workspaceId}/sources/upload`, { method: 'POST', body: new FormData(formEl) });
      const up = await r.json();
      if (!r.ok) return setStatus(typeof up.detail === 'string' ? up.detail : 'Upload failed.');
      formEl.reset();
      for (;;) {
        const job = await (await fetch(`${API}/v1/jobs/${up.job_id}`)).json();
        if (job.status === 'failed') {
          setStatus(`Pipeline failed: ${job.error} The evidence from before this upload is still below.`);
          return onDone();
        }
        if (job.status === 'skipped') {
          setStatus('A newer upload took over and reads this file too. Reload the page when it is done.');
          return onDone();
        }
        if (job.status === 'completed') break;
        setStatus(`Pipeline ${job.status}...`);
        await new Promise(done => setTimeout(done, 1500));
      }
      setStatus('Done. Review the evidence below.');
      onDone();
    } catch {
      setStatus('The API could not be reached.');
    }
  };

  return (
    <form onSubmit={submit} className="card space-y-3">
      <label className="block text-sm">Source type
        <select name="source_type" className="input" value={kind} onChange={e => setKind(e.target.value)}>
          <option>markdown</option><option>text</option><option>pdf</option>
        </select>
      </label>
      {kind === 'pdf' && <p className="text-xs text-gray-600">Only the text stored in a PDF is read. Scanned pages and pictures are not, and columns and tables can come out in the wrong order.</p>}
      <label className="block text-sm">File
        <input name="file" type="file" required accept=".pdf,.txt,.md,.markdown" className="block" />
      </label>
      <Button type="submit">Upload and run</Button>
      {status && <p role="status" className="text-sm">{status}</p>}
    </form>
  );
}
