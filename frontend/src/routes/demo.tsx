import { Outlet, createFileRoute } from '@tanstack/react-router';
import { AppHeader } from '../components/app-header';

// The demo app (review and evaluation screens) under /demo, with its own header.
export const Route = createFileRoute('/demo')({ component: DemoLayout });

function DemoLayout() {
  return <><AppHeader /><Outlet /></>;
}
