import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { ApiError, REFRESH_CODES } from './api/errors';
import { AppShell } from './components/AppShell';
import { ToastProvider } from './components/Toast';
import { BuyerGoldenHour } from './pages/buyer/BuyerGoldenHour';
import { LunchPage } from './pages/buyer/MealPlanPage';
import { OrdersPage } from './pages/buyer/OrdersPage';
import { Landing } from './pages/Landing';
import { CookPlanPage } from './pages/merchant/CookPlanPage';
import { DaySummaryPage } from './pages/merchant/DaySummaryPage';
import { GoldenHourPage } from './pages/merchant/GoldenHourPage';
import { IngredientsPage } from './pages/merchant/IngredientsPage';
import { ItemSettingsPage } from './pages/merchant/ItemSettingsPage';
import { TodayPage } from './pages/merchant/TodayPage';
import { NotFound } from './pages/NotFound';

function makeQueryClient(): QueryClient {
  const client: QueryClient = new QueryClient({
    queryCache: new QueryCache(),
    mutationCache: new MutationCache({
      // Any successful write changes the session: reload every visible screen (and /clock → version).
      onSuccess: () => client.invalidateQueries(),
      // Stale screen (phase moved, object already locked, price changed…): refetch /clock and everything.
      onError: (err) => {
        if (err instanceof ApiError && (REFRESH_CODES.has(err.code) || err.uncertain)) void client.invalidateQueries();
      },
    }),
    defaultOptions: {
      queries: {
        staleTime: 2000,
        refetchOnWindowFocus: true,
        retry: (count, err) => err instanceof ApiError && err.uncertain && count < 2,
      },
      mutations: { retry: false },
    },
  });
  return client;
}

export function App() {
  const [queryClient] = useState(makeQueryClient);
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<Landing />} />
            <Route path="/app" element={<AppShell />}>
              <Route index element={<Navigate to="quan" replace />} />
              <Route path="quan" element={<TodayPage />} />
              <Route path="quan/nguyen-lieu" element={<IngredientsPage />} />
              <Route path="quan/bep" element={<CookPlanPage />} />
              <Route path="quan/gio-vang" element={<GoldenHourPage />} />
              <Route path="quan/tong-ket" element={<DaySummaryPage />} />
              <Route path="quan/cai-dat" element={<ItemSettingsPage />} />
              {/* Old addresses: kept so earlier links still land on the merged screens. */}
              <Route path="quan/ke-hoach-nau" element={<Navigate to="/app/quan/bep" replace />} />
              <Route path="quan/lay-mon" element={<Navigate to="/app/quan" replace />} />
              <Route path="nguoi-mua" element={<LunchPage />} />
              <Route path="nguoi-mua/gio-vang" element={<BuyerGoldenHour />} />
              <Route path="nguoi-mua/don-cua-toi" element={<OrdersPage />} />
              <Route path="nguoi-mua/dat-trong-ngay" element={<Navigate to="/app/nguoi-mua" replace />} />
              <Route path="*" element={<NotFound />} />
            </Route>
            <Route path="*" element={<NotFound />} />
          </Routes>
        </BrowserRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
}
