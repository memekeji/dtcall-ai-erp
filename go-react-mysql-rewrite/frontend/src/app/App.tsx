import { useEffect, useState } from "react";
import { AppShell, type AppPage } from "../shared/layout/AppShell";
import { Dashboard } from "../modules/home/Dashboard";
import { AdminConsole } from "../modules/admin/AdminConsole";
import { StorageConsole } from "../modules/storage/StorageConsole";
import { EnterpriseConsole } from "../modules/enterprise/EnterpriseConsole";
import { PersonalNotesConsole } from "../modules/personal/PersonalNotesConsole";
import { PersonalTasksConsole } from "../modules/personal/PersonalTasksConsole";
import { PersonalContactsConsole } from "../modules/personal/PersonalContactsConsole";
import { WorkRecordsConsole } from "../modules/personal/WorkRecordsConsole";
import { WorkReportsConsole } from "../modules/personal/WorkReportsConsole";
import { PersonalNoticesConsole } from "../modules/personal/PersonalNoticesConsole";
import { MeetingMinutesConsole } from "../modules/personal/MeetingMinutesConsole";

export function App() {
  const [page, setPage] = useState<AppPage>(() => (window.location.hash.slice(1) as AppPage) || "home");

  useEffect(() => {
    const onHashChange = () => setPage((window.location.hash.slice(1) as AppPage) || "home");
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  return (
    <AppShell page={page} onNavigate={(next) => { window.location.hash = next; }}>
      {page === "home" ? <Dashboard /> : page === "storage" ? <StorageConsole /> : page === "enterprise" ? <EnterpriseConsole /> : page === "personal-notes" ? <PersonalNotesConsole /> : page === "personal-tasks" ? <PersonalTasksConsole /> : page === "personal-contacts" ? <PersonalContactsConsole /> : page === "work-records" ? <WorkRecordsConsole /> : page === "work-reports" ? <WorkReportsConsole /> : page === "personal-notices" ? <PersonalNoticesConsole mode="notice" /> : page === "company-news" ? <PersonalNoticesConsole mode="news" /> : page === "meeting-minutes" ? <MeetingMinutesConsole /> : <AdminConsole page={page} />}
    </AppShell>
  );
}

