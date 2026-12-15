import { createFileRoute, redirect } from '@tanstack/react-router';

// The evaluation screen moved to /demo/evaluation; keep old links working.
export const Route = createFileRoute('/evaluation')({
  beforeLoad: () => { throw redirect({ to: '/demo/evaluation' }); },
});
