import { AppShell } from "../shared/layout/AppShell";
import { Dashboard } from "../modules/home/Dashboard";

export function App() {
  return (
    <AppShell>
      <Dashboard />
    </AppShell>
  );
}

