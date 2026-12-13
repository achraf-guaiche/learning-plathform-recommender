import { Route, Routes } from 'react-router'
import { GuestOnly, RequireAccount, RequireRole } from './auth/guards'
import { AppLayout, GuestLayout } from './components/layouts'
import { ActivityPage } from './pages/ActivityPage'
import { ContentEditPage } from './pages/admin/ContentEditPage'
import { ContentsPage } from './pages/admin/ContentsPage'
import { UsersPage } from './pages/admin/UsersPage'
import { CatalogPage } from './pages/CatalogPage'
import { ConsentPage } from './pages/ConsentPage'
import { ContentPage } from './pages/ContentPage'
import { ForgotPasswordPage } from './pages/ForgotPasswordPage'
import { HomePage } from './pages/HomePage'
import { LoginPage } from './pages/LoginPage'
import { NotFoundPage } from './pages/NotFoundPage'
import { RegisterPage } from './pages/RegisterPage'
import { ResetPasswordPage } from './pages/ResetPasswordPage'
import { SystemPage } from './pages/SystemPage'
import { TopicsPage } from './pages/TopicsPage'
import { YourDataPage } from './pages/YourDataPage'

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
          <Route path="catalog" element={<CatalogPage />} />
          <Route path="contents/:id" element={<ContentPage />} />
          <Route path="your-data" element={<YourDataPage />} />
          <Route
            path="consent"
            element={
              <RequireRole roles={['learner']}>
                <ConsentPage />
              </RequireRole>
            }
          />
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
          <Route
            path="admin/users"
            element={
              <RequireRole roles={['admin']}>
                <UsersPage />
              </RequireRole>
            }
          />
          <Route path="admin/contents">
            <Route
              index
              element={
                <RequireRole roles={['admin']}>
                  <ContentsPage />
                </RequireRole>
              }
            />
            <Route
              path="new"
              element={
                <RequireRole roles={['admin']}>
                  <ContentEditPage />
                </RequireRole>
              }
            />
            <Route
              path=":id"
              element={
                <RequireRole roles={['admin']}>
                  <ContentEditPage />
                </RequireRole>
              }
            />
          </Route>
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Route>
    </Routes>
  )
}
