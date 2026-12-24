import { Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./layout/AppShell";
import { DashboardPage } from "./pages/DashboardPage";
import { ExerciseDetailPage } from "./pages/ExerciseDetailPage";
import { EvaluationHistoryDetailPage } from "./pages/EvaluationHistoryDetailPage";
import { ExercisesPage } from "./pages/ExercisesPage";
import { HistoryPage } from "./pages/HistoryPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { AboutPage } from "./pages/AboutPage";
import { CustomEvaluatorPage } from "./pages/CustomEvaluatorPage";
import { CustomHistoryDetailPage } from "./pages/CustomHistoryDetailPage";

export function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<DashboardPage />} />
        <Route path="exercises" element={<ExercisesPage />} />
        <Route path="exercises/:slug" element={<ExerciseDetailPage />} />
        <Route path="custom-evaluator" element={<CustomEvaluatorPage />} />
        <Route path="history/:evaluationId" element={<EvaluationHistoryDetailPage />} />
        <Route path="history/custom/:evaluationId" element={<CustomHistoryDetailPage />} />
        <Route path="history" element={<HistoryPage />} />
        <Route path="about" element={<AboutPage />} />
        <Route path="settings" element={<Navigate to="/about" replace />} />
        <Route path="404" element={<NotFoundPage />} />
        <Route path="*" element={<Navigate to="/404" replace />} />
      </Route>
    </Routes>
  );
}
