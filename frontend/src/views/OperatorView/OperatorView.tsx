import { useState } from 'react'
import { TranscriptionPanel } from '../../components/TranscriptionPanel/TranscriptionPanel'
import { ScreenPreviewBar } from '../../components/ScreenPreviewBar/ScreenPreviewBar'
import { ScripturePanel } from '../../components/ScripturePanel/ScripturePanel'
import { TypingScannerPanel } from '../../components/TypingScannerPanel/TypingScannerPanel'
import { ServiceOrder } from '../../components/ServiceOrder/ServiceOrder'
import { useOperatorSocket } from '../../hooks/useOperatorSocket'
import { useAudioCapture } from '../../hooks/useAudioCapture'
import { useSessionStore } from '../../stores/sessionStore'

type PanelTab = 'live' | 'typing'

export function OperatorView() {
  const { startSession, stopSession, preloadModel } = useOperatorSocket()
  const { setLive, activeModel, setActiveModel } = useSessionStore()
  const {
    startCapture,
    startFileCapture,
    stopCapture,
    pauseCapture,
    resumeCapture,
    isPaused,
    micError,
    fileMode,
    fileName,
    fileProgress,
    fileDuration,
    fileElapsed,
    devices,
    deviceId,
    setDeviceId,
  } = useAudioCapture()
  const [activeTab, setActiveTab] = useState<PanelTab>('live')
  const handleStart = (sessionId?: string) => {
    startSession(sessionId, activeModel)
    startCapture()
  }

  const handleStop = (sessionId?: string) => {
    setLive(false)   // optimistic: don't wait for backend confirmation
    stopSession(sessionId)
    stopCapture()
  }

  return (
    <div className="flex h-screen bg-[#0f0d1a] overflow-hidden">
      {/* ── Left column: Transcription + Service Order ─────────── */}
      <div className="flex flex-col w-[280px] shrink-0 border-r border-white/8">
        <div className="flex-1 min-h-0">
          <TranscriptionPanel
            onStart={handleStart}
            onStop={handleStop}
            onPause={pauseCapture}
            onResume={resumeCapture}
            isPaused={isPaused}
            micError={micError}
            fileMode={fileMode}
            fileName={fileName}
            fileProgress={fileProgress}
            fileDuration={fileDuration}
            fileElapsed={fileElapsed}
            devices={devices}
            deviceId={deviceId}
            onDeviceChange={setDeviceId}
            onFileSelect={(file) => { handleStop(); startSession(undefined, activeModel); startFileCapture(file, () => stopSession()) }}
            selectedModel={activeModel}
            onModelChange={(model) => { setActiveModel(model); preloadModel(model) }}

          />
        </div>
        <div className="h-[200px] shrink-0 border-t border-white/8">
          <ServiceOrder />
        </div>
      </div>

      {/* ── Main column: Screen previews + tabbed scripture panels ── */}
      <div className="flex flex-col flex-1 min-w-0">
        <div className="h-[40%] shrink-0 border-b border-white/8 overflow-y-auto">
          <ScreenPreviewBar />
        </div>

        {/* Tab strip */}
        <div className="flex items-center gap-0 px-4 pt-2 shrink-0 border-b border-white/8">
          {(['live', 'typing'] as PanelTab[]).map((tab) => (
            <button
              key={tab}
              onClick={() => setActiveTab(tab)}
              className={`px-3 py-1.5 text-xs font-semibold tracking-wide transition-all border-b-2 -mb-px ${
                activeTab === tab
                  ? 'text-violet-400 border-violet-500'
                  : 'text-white/35 border-transparent hover:text-white/60'
              }`}
            >
              {tab === 'live' ? 'Context Search' : 'Direct Reference'}
            </button>
          ))}
        </div>

        {/* Active panel */}
        <div className="flex-1 min-h-0">
          {activeTab === 'live' ? <ScripturePanel /> : <TypingScannerPanel />}
        </div>
      </div>
    </div>
  )
}
