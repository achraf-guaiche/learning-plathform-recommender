import { Route, Routes } from 'react-router'
import { GuestOnly, RequireAccount, RequireRole } from './auth/guards'
import { AppLayout, GuestLayout } from './components/layouts'
import { ActivityPage } from './pages/ActivityPage'
import { ForgotPasswordPage } from './pages/ForgotPasswordPage'
import { HomePage } from './pages/HomePage'
import { LoginPage } from './pages/LoginPage'
import { NotFoundPage } from './pages/NotFoundPage'
import { RegisterPage } from './pages/RegisterPage'
import { ResetPasswordPage } from './pages/ResetPasswordPage'
import { SystemPage } from './pages/SystemPage'
import { TopicsPage } from './pages/TopicsPage'

export function App() {
  return (
    <Routes>
      <Route element={<GuestLayout />}>
        <Route element={<GuestOnly />}>
          <Route path="login" element={<LoginPage />} />
          <Route path="register" element={<RegisterPage />} />
          <Route path="forgot-password" element={<ForgotPasswordPage />} />
        </Route>
        <Route path="reset-password" element={<ResetPasswordPage />} />
      </Route>
      <Route element={<RequireAccount />}>
        <Route element={<AppLayout />}>
          <Route index element={<HomePage />} />
          <Route
            path="topics"
            element={
              <RequireRole roles={['learner']}>
                <TopicsPage />
              </RequireRole>
            }
          />
          <Route
            path="system"
            element={
              <RequireRole roles={['developer', 'admin']}>
                <SystemPage />
              </RequireRole>
            }
          />
          <Route
            path="activity"
            element={
              <RequireRole roles={['admin']}>
                <ActivityPage />
              </RequireRole>
            }
          />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Route>
    </Routes>
  )
}
