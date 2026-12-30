import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Bug, Copy, ExternalLink } from 'lucide-react';
import { api } from '../lib/api';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog';

declare const __APP_VERSION__: string; // set by vite.config.ts

/** Longer than this, GitHub turns the address away: the text is copied instead. */
const MAX_URL = 7500;

function Report({ body, repo }: { body: string; repo: string }) {
  const [text, setText] = useState(body);
  const [copied, setCopied] = useState(false);
  const url = repo ? `${repo}/issues/new?body=${encodeURIComponent(text)}` : '';
  const fits = !!url && url.length <= MAX_URL;
  return (
    <>
      <textarea value={text} onChange={(e) => { setText(e.target.value); setCopied(false); }} rows={16}
        aria-label="What the report says"
        className="w-full rounded-md border bg-background p-2 font-mono text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring" />
      <div className="flex flex-wrap items-center gap-2">
        {fits && (
          <Button size="sm" asChild>
            <a href={url} target="_blank" rel="noopener noreferrer"><ExternalLink className="size-4" /> Open on GitHub</a>
          </Button>
        )}
        <Button size="sm" variant="outline" onClick={async () => { await navigator.clipboard.writeText(text); setCopied(true); }}>
          <Copy className="size-4" /> {copied ? 'Copied' : 'Copy'}
        </Button>
        {!fits && repo && (
          <span className="text-xs text-muted-foreground">
            Too long to open directly: copy it, then paste it into a new issue at {repo}/issues.
          </span>
        )}
      </div>
    </>
  );
}

/** Admin → Speed and errors: a GitHub issue's text, with names hidden, for
 *  the person to read, change and send themselves. The app sends nothing. */
export function ReportProblem() {
  const [open, setOpen] = useState(false);
  const report = useQuery({ queryKey: ['report'], queryFn: () => api.report(__APP_VERSION__ || ''), enabled: open, staleTime: 0 });
  return (
    <>
      <Button size="sm" variant="outline" onClick={() => setOpen(true)}><Bug className="size-4" /> Report a problem</Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-2xl">
          <DialogTitle>Report a problem</DialogTitle>
          <DialogDescription>
            This becomes a public issue on GitHub, and only if you send it. Profile, account and phone names, emails,
            long numbers and ids are already replaced with [hidden]; read it through and take out anything else.
          </DialogDescription>
          {report.isLoading && <p className="text-sm text-muted-foreground">Putting it together…</p>}
          {report.error && <p className="text-sm text-destructive">{(report.error as Error).message}</p>}
          {report.data && <Report key={report.data.body} body={report.data.body} repo={report.data.repo} />}
        </DialogContent>
      </Dialog>
    </>
  );
}
