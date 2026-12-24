'use client';
import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { Button } from '../../components/ui/button';
import { Input } from '../../components/ui/input';

const API = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

type Workspace = {
  workspace_id: string;
  title: string;
  thesis: string;
  created_at: string;
};

export default function WorkspacesPage() {
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [loading, setLoading] = useState(true);
  const [title, setTitle] = useState('');
  const [error, setError] = useState('');
  const router = useRouter();

  useEffect(() => {
    const load = async () => {
      try {
        const r = await fetch(`${API}/v1/workspaces`);
        if (r.ok) {
          setWorkspaces(await r.json());
        }
      } catch (e) {
        console.error('Failed to load workspaces', e);
      } finally {
        setLoading(false);
      }
    };
    load();
  }, []);

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const r = await fetch(`${API}/v1/workspaces`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title }),
      });
      if (r.ok) return router.push(`/workspaces/${(await r.json()).workspace_id}`);
      setError('The workspace could not be created.');
    } catch {
      setError('The API could not be reached.');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex justify-between items-center">
        <h1 className="text-2xl font-bold">Research Workspaces</h1>
      </div>
      <form onSubmit={create} className="card flex gap-3">
        <Input aria-label="Workspace title" placeholder="Workspace title" required value={title} onChange={e => setTitle(e.target.value)} />
        <Button type="submit">Create</Button>
      </form>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}

      {loading ? (
        <p>Loading workspaces...</p>
      ) : (
        <div className="grid gap-4">
          {workspaces.length === 0 ? (
            <div className="card text-center py-12 text-gray-500">
              No workspaces yet. Create one above.
            </div>
          ) : (
            workspaces.map((w) => (
              <div key={w.workspace_id} className="card hover:border-gray-400 transition-colors">
                <div className="flex justify-between items-start">
                  <div>
                    <h2 className="text-xl font-semibold">
                      <Link href={`/workspaces/${w.workspace_id}`} className="hover:underline text-blue-600">
                        {w.title || 'Untitled Workspace'}
                      </Link>
                    </h2>
                    <p className="text-gray-600 mt-1">{w.thesis}</p>
                    <div className="text-xs text-gray-400 mt-2">
                      ID: {w.workspace_id} • Created: {new Date(w.created_at).toLocaleString()}
                    </div>
                  </div>
                  <Link href={`/workspaces/${w.workspace_id}`} className="text-sm font-medium text-gray-500 hover:text-gray-900 border px-3 py-1 rounded">
                    Open
                  </Link>
                </div>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
