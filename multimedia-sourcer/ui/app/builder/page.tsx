'use client'; import React,{useEffect,useState} from 'react'; import Link from 'next/link'; const API=process.env.NEXT_PUBLIC_API_URL||'http://localhost:8000';
export default function Artifacts(){const[P,setP]=useState<any[]>([]); useEffect(()=>{(async()=>{const r=await fetch(`${API}/v1/artifacts`);setP(await r.json());})()},[]); return(<div className="card"><h2 className="text-xl font-semibold mb-2">Export Artifacts</h2>      <ul className="space-y-2">
        {P.map(p=>(
          <li key={p.artifact_id||p.pack_id} className="border rounded p-3">
            <div className="flex justify-between items-start">
              <div>
                <h3 className="font-semibold text-lg">
                  <Link href={`/artifacts/${p.artifact_id||p.pack_id}`} className="hover:underline text-blue-600">
                    {p.title}
                  </Link>
                </h3>
                <div className="text-xs text-gray-400">{p.artifact_id||p.pack_id}</div>
              </div>
              <Link href={`/artifacts/${p.artifact_id||p.pack_id}`} className="text-xs font-medium border px-2 py-1 rounded hover:bg-gray-50">
                View Report
              </Link>
            </div>
            <div className="mt-3 flex gap-4 border-t pt-2">
              {Object.entries(p.exports||{}).map(([k,v])=>(
                <a key={k} className="text-sm text-gray-600 hover:text-blue-600 underline flex gap-1 items-center" href={`${API.replace(/\/$/,'')}/exports/${(v as string).split('/').pop()}`} target="_blank" rel="noreferrer">
                  <span className="uppercase text-[10px] font-bold opacity-60">{k}</span>
                  Download
                </a>
              ))}
            </div>
          </li>
        ))}
      </ul>
</div>);} 

