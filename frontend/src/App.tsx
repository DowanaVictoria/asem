import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { LandingView } from './views/LandingView/LandingView'
import { OperatorView } from './views/OperatorView/OperatorView'
import { ScreenView } from './views/ScreenView/ScreenView'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<LandingView />} />
        <Route path="/operator" element={<OperatorView />} />
        <Route path="/screen/:screenId" element={<ScreenView />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  )
}
