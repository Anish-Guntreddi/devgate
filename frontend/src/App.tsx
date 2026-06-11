import { Navigate, Route, Routes } from 'react-router-dom';
import { ProtectedRoute, useAuth } from './auth/AuthContext';
import { IS_DEMO } from './demo';
import DemoBanner from './demo/DemoBanner';
import LoginPage from './pages/LoginPage';
import RegisterPage from './pages/RegisterPage';
import ApisPage from './pages/ApisPage';
import ApiDetailPage from './pages/ApiDetailPage';

export default function App() {
  const { token } = useAuth();

  return (
    <>
      {IS_DEMO && <DemoBanner />}
      <Routes>
        <Route
          path="/login"
          element={token ? <Navigate to="/apis" replace /> : <LoginPage />}
        />
        <Route
          path="/register"
          element={token ? <Navigate to="/apis" replace /> : <RegisterPage />}
        />
        <Route
          path="/apis"
          element={
            <ProtectedRoute>
              <ApisPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/apis/:id"
          element={
            <ProtectedRoute>
              <ApiDetailPage />
            </ProtectedRoute>
          }
        />
        <Route path="/" element={<Navigate to="/apis" replace />} />
        <Route path="*" element={<Navigate to="/apis" replace />} />
      </Routes>
    </>
  );
}
