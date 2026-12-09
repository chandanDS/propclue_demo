import { lazy, StrictMode, Suspense, useLayoutEffect, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthProvider, RequireAuth } from "./lib/auth";
import { ToastProvider } from "./ui/kit";
import { Forgot, Reset, SignIn, SignUp } from "./pages/auth/AuthPages";
import "./styles.css";

const Landing = lazy(() => import("./pages/Landing"));
const Onboarding = lazy(() => import("./pages/Onboarding"));
const Builders = lazy(() => import("./pages/Builders"));
const MapPage = lazy(() => import("./pages/MapPage"));
const Privacy = lazy(() => import("./pages/Privacy"));
const PrivacyPolicy = lazy(() => import("./pages/Legal").then((m) => ({ default: m.PrivacyPolicy })));
const Terms = lazy(() => import("./pages/Legal").then((m) => ({ default: m.Terms })));
const Search = lazy(() => import("./pages/buyer/Search"));
const ProjectPage = lazy(() => import("./pages/buyer/ProjectPage"));
const Compare = lazy(() => import("./pages/buyer/Compare"));
const Saved = lazy(() => import("./pages/buyer/Saved"));
const Enquiries = lazy(() => import("./pages/builder/Enquiries"));
const Portfolio = lazy(() => import("./pages/builder/Portfolio"));
const Campaigns = lazy(() => import("./pages/builder/Campaigns"));
const Demand = lazy(() => import("./pages/builder/Demand"));
const Leads = lazy(() => import("./pages/builder/Leads"));
const Sites = lazy(() => import("./pages/builder/Sites"));
const Partner = lazy(() => import("./pages/partner/Partner"));
const Platform = lazy(() => import("./pages/admin/Platform"));
const DataCoverage = lazy(() => import("./pages/admin/DataCoverage"));
const Markets = lazy(() => import("./pages/admin/Markets"));

// A new page opens at its top, not at the scroll position of the page before it.
function ScrollToTop() {
  const { pathname, hash } = useLocation();
  useLayoutEffect(() => { if (!hash) window.scrollTo(0, 0); }, [pathname, hash]);
  return null;
}

const client = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } });

const builder = (page: ReactNode) => <RequireAuth roles={["builder"]}>{page}</RequireAuth>;
const admin = (page: ReactNode) => <RequireAuth roles={["admin"]}>{page}</RequireAuth>;

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <AuthProvider>
        <ToastProvider>
          <BrowserRouter>
            <ScrollToTop />
            <Suspense fallback={<div className="page-loading" aria-label="Loading" />}>
              <Routes>
                <Route path="/" element={<Landing />} />
                <Route path="/start" element={<Onboarding />} />
                <Route path="/builders" element={<Builders />} />
                <Route path="/map" element={<MapPage />} />
                <Route path="/signin" element={<SignIn />} />
                <Route path="/signup" element={<SignUp />} />
                <Route path="/forgot" element={<Forgot />} />
                <Route path="/reset" element={<Reset />} />
                <Route path="/search" element={<Search />} />
                <Route path="/projects/:id" element={<ProjectPage />} />
                <Route path="/compare" element={<Compare />} />
                <Route path="/me" element={<RequireAuth roles={["buyer"]}><Saved /></RequireAuth>} />
                <Route path="/privacy" element={<RequireAuth><Privacy /></RequireAuth>} />
                <Route path="/legal/privacy" element={<PrivacyPolicy />} />
                <Route path="/legal/terms" element={<Terms />} />
                <Route path="/builder" element={builder(<Enquiries />)} />
                <Route path="/builder/portfolio" element={builder(<Portfolio />)} />
                <Route path="/builder/campaigns" element={builder(<Campaigns />)} />
                <Route path="/builder/demand" element={builder(<Demand />)} />
                <Route path="/builder/leads" element={builder(<Leads />)} />
                <Route path="/builder/sites" element={builder(<Sites />)} />
                <Route path="/partner" element={<RequireAuth roles={["channel_partner"]}><Partner /></RequireAuth>} />
                <Route path="/admin" element={admin(<Platform />)} />
                <Route path="/admin/data" element={admin(<DataCoverage />)} />
                <Route path="/admin/markets" element={admin(<Markets />)} />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </Suspense>
          </BrowserRouter>
        </ToastProvider>
      </AuthProvider>
    </QueryClientProvider>
  </StrictMode>,
);
