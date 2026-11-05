import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import './index.css'
import App from './App.jsx'
import Login from './pages/Login.jsx'
import Setup from './pages/Setup.jsx'
import Activate from './pages/Activate.jsx'
import { SetupProvider, RequireSetup, SetupOnlyRoute, ActivateOnlyRoute } from './setup/SetupProvider.jsx'
import { AuthProvider } from './auth/AuthContext.jsx'
import { ProtectedRoute, PublicOnlyRoute } from './auth/ProtectedRoute.jsx'
import { ToastProvider } from './toast/ToastProvider.jsx'
import ErrorBoundary from './components/ErrorBoundary.jsx'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <ErrorBoundary fullScreen>
      <BrowserRouter>
        <ToastProvider>
          <AuthProvider>
            <SetupProvider>
              <Routes>
                <Route path="/setup" element={<SetupOnlyRoute><Setup /></SetupOnlyRoute>} />
                <Route path="/activate" element={<ActivateOnlyRoute><Activate /></ActivateOnlyRoute>} />
                <Route path="/login" element={<RequireSetup><PublicOnlyRoute><Login /></PublicOnlyRoute></RequireSetup>} />
                <Route path="/" element={<RequireSetup><ProtectedRoute><App /></ProtectedRoute></RequireSetup>} />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </SetupProvider>
          </AuthProvider>
        </ToastProvider>
      </BrowserRouter>
    </ErrorBoundary>
  </StrictMode>,
)
