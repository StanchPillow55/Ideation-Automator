'use client';
import React, { useEffect, useState } from 'react';
import Link from 'next/link';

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

  return (
    <div className="space-y-6">
      <div className="flex justify-between items-center">
        <h1 className="text-2xl font-bold">Research Workspaces</h1>
        <a href="/sources" className="btn text-sm">Create New (via Sources)</a>
      </div>

      {loading ? (
        <p>Loading workspaces...</p>
      ) : (
        <div className="grid gap-4">
          {workspaces.length === 0 ? (
            <div className="card text-center py-12 text-gray-500">
              No workspaces found. Create a source to get started.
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
