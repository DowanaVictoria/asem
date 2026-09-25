import { useCallback, useRef, useState, useEffect } from 'react'

const AUDIO_WS_URL = 'ws://localhost:8000/ws/audio'
const TARGET_RATE  = 16000
const BUFFER_SIZE  = 8192   // ~512 ms at 16 kHz

export interface AudioDevice {
  deviceId: string
  label: string
}

// Average every channel down to one. Reading only channel 0 silently drops
// content whenever a file isn't mono with identical L/R (common for AAC/M4A
// recordings from phones or Zoom/Teams exports) — MP3 voice exports mostly
// hide this because they're usually mono or have duplicate channels, but a
// real stereo file would transcribe a degraded/partial signal.
function downmixToMono(buffer: AudioBuffer): Float32Array {
  if (buffer.numberOfChannels === 1) {
    return buffer.getChannelData(0)
  }
  const length = buffer.length
  const mixed = new Float32Array(length)
  for (let ch = 0; ch < buffer.numberOfChannels; ch++) {
    const data = buffer.getChannelData(ch)
    for (let i = 0; i < length; i++) {
      mixed[i] += data[i] / buffer.numberOfChannels
    }
  }
  return mixed
}

export function useAudioCapture() {
  const [isCapturing, setIsCapturing]   = useState(false)
  const [isPaused,    setIsPaused]      = useState(false)
  const [micError,    setMicError]      = useState<string | null>(null)
  const [devices,     setDevices]       = useState<AudioDevice[]>([])
  const [deviceId,    setDeviceId]      = useState<string>('default')
  const [fileMode,     setFileMode]     = useState(false)
  const [fileName,     setFileName]     = useState<string | null>(null)
  const [fileProgress, setFileProgress] = useState(0)
  const [fileDuration, setFileDuration] = useState(0)
  const [fileElapsed,  setFileElapsed]  = useState(0)

  const wsRef              = useRef<WebSocket | null>(null)
  const contextRef         = useRef<AudioContext | null>(null)
  const processorRef       = useRef<ScriptProcessorNode | null>(null)
  const streamRef          = useRef<MediaStream | null>(null)
  const fileTimerRef       = useRef<ReturnType<typeof setTimeout> | null>(null)
  const playbackContextRef = useRef<AudioContext | null>(null)
  const playbackSourceRef  = useRef<AudioBufferSourceNode | null>(null)

  // File playback state kept in refs so pause/resume can access them
  const filePcmRef          = useRef<Float32Array | null>(null)
  const fileOffsetRef       = useRef(0)
  const fileTotalSamplesRef = useRef(0)
  const fileDurationSecRef  = useRef(0)
  const fileOnCompleteRef   = useRef<(() => void) | undefined>(undefined)

  // Load available audio input devices
  const loadDevices = useCallback(async () => {
    try {
      const devices = await navigator.mediaDevices.enumerateDevices()
      const inputs = devices
        .filter((d) => d.kind === 'audioinput')
        .map((d) => ({
          deviceId: d.deviceId,
          label: d.label || `Microphone (${d.deviceId.slice(0, 8)})`,
        }))
      setDevices(inputs)
    } catch {
      // Silently ignore — device list is optional
    }
  }, [])

  useEffect(() => {
    loadDevices()
    navigator.mediaDevices.addEventListener('devicechange', loadDevices)
    return () => navigator.mediaDevices.removeEventListener('devicechange', loadDevices)
  }, [loadDevices])

  const stopCapture = useCallback(() => {
    if (fileTimerRef.current) {
      clearTimeout(fileTimerRef.current)
      fileTimerRef.current = null
    }
    processorRef.current?.disconnect()
    processorRef.current = null
    contextRef.current?.close().catch(() => {})
    contextRef.current = null
    streamRef.current?.getTracks().forEach((t) => t.stop())
    streamRef.current = null
    wsRef.current?.close()
    wsRef.current = null
    playbackSourceRef.current?.stop()
    playbackSourceRef.current = null
    playbackContextRef.current?.close().catch(() => {})
    playbackContextRef.current = null
    // Reset all file playback state
    filePcmRef.current    = null
    fileOffsetRef.current = 0
    setIsCapturing(false)
    setIsPaused(false)
    setFileMode(false)
    setFileName(null)
    setFileProgress(0)
    setFileDuration(0)
    setFileElapsed(0)
  }, [])

  // ── Connect WebSocket helper ───────────────────────────────────────────────
  const connectWS = useCallback((): Promise<WebSocket> => {
    const ws = new WebSocket(AUDIO_WS_URL)
    wsRef.current = ws
    return new Promise((resolve, reject) => {
      ws.onopen  = () => resolve(ws)
      ws.onerror = () => reject(new Error('Could not connect to audio backend'))
      setTimeout(() => reject(new Error('Audio WebSocket timed out')), 5000)
    })
  }, [])

  // ── Live microphone / device capture ──────────────────────────────────────
  const startCapture = useCallback(async (overrideDeviceId?: string) => {
    setMicError(null)
    setFileMode(false)
    setFileName(null)
    setFileProgress(0)
    setFileDuration(0)
    setFileElapsed(0)
    setIsPaused(false)
    try {
      const selectedDevice = overrideDeviceId ?? deviceId
      const constraints: MediaStreamConstraints = {
        audio: selectedDevice === 'default' ? true : { deviceId: { exact: selectedDevice } },
        video: false,
      }
      const stream = await navigator.mediaDevices.getUserMedia(constraints)
      streamRef.current = stream

      loadDevices()

      const context = new AudioContext({ sampleRate: TARGET_RATE })
      contextRef.current = context

      const ws = await connectWS()
      ws.onclose = () => setIsCapturing(false)

      const source    = context.createMediaStreamSource(stream)
      const processor = context.createScriptProcessor(BUFFER_SIZE, 1, 1)
      processorRef.current = processor

      processor.onaudioprocess = (e) => {
        if (ws.readyState !== WebSocket.OPEN) return
        ws.send(new Float32Array(e.inputBuffer.getChannelData(0)).buffer)
      }

      source.connect(processor)
      processor.connect(context.destination)
      setIsCapturing(true)
    } catch (err) {
      setMicError(err instanceof Error ? err.message : 'Microphone error')
      stopCapture()
    }
  }, [deviceId, connectWS, loadDevices, stopCapture])

  // ── Pause / Resume ────────────────────────────────────────────────────────
  const pauseCapture = useCallback(() => {
    if (fileTimerRef.current) {
      // File mode: freeze the send loop and pause playback
      clearTimeout(fileTimerRef.current)
      fileTimerRef.current = null
      playbackContextRef.current?.suspend().catch(() => {})
    } else if (contextRef.current) {
      // Live mode: suspend audio context
      contextRef.current.suspend().catch(() => {})
    }
    setIsPaused(true)
  }, [])

  const resumeCapture = useCallback(() => {
    if (filePcmRef.current) {
      // File mode: restart send loop from current offset
      const pcmFull      = filePcmRef.current
      const totalSamples = fileTotalSamplesRef.current
      const durationSec  = fileDurationSecRef.current
      const onComplete   = fileOnCompleteRef.current

      const sendNext = () => {
        if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
          stopCapture()
          onComplete?.()
          return
        }
        if (fileOffsetRef.current >= totalSamples) {
          stopCapture()
          onComplete?.()
          return
        }
        const chunk = pcmFull.slice(fileOffsetRef.current, fileOffsetRef.current + BUFFER_SIZE)
        wsRef.current.send(new Float32Array(chunk).buffer)
        fileOffsetRef.current += BUFFER_SIZE
        const elapsed = Math.min(fileOffsetRef.current / TARGET_RATE, durationSec)
        setFileElapsed(elapsed)
        setFileProgress(elapsed / durationSec)
        fileTimerRef.current = setTimeout(sendNext, (BUFFER_SIZE / TARGET_RATE) * 1000)
      }
      playbackContextRef.current?.resume().catch(() => {})
      sendNext()
    } else if (contextRef.current) {
      // Live mode: resume audio context
      contextRef.current.resume().catch(() => {})
    }
    setIsPaused(false)
  }, [stopCapture])

  // ── File-based audio streaming ─────────────────────────────────────────────
  const startFileCapture = useCallback(async (file: File, onComplete?: () => void) => {
    setMicError(null)
    setFileMode(true)
    setFileName(file.name)
    setIsPaused(false)
    try {
      const ws = await connectWS()
      ws.onclose = () => setIsCapturing(false)

      const arrayBuffer = await file.arrayBuffer()
      const decodeCtx   = new AudioContext({ sampleRate: TARGET_RATE })
      const audioBuffer = await decodeCtx.decodeAudioData(arrayBuffer)
      await decodeCtx.close()

      const pcmFull      = downmixToMono(audioBuffer)
      const totalSamples = pcmFull.length
      const durationSec  = totalSamples / TARGET_RATE

      // Play audio through speakers in sync with the send loop
      const playbackContext = new AudioContext({ sampleRate: TARGET_RATE })
      const playbackSource  = playbackContext.createBufferSource()
      playbackSource.buffer = audioBuffer
      playbackSource.connect(playbackContext.destination)
      playbackSource.start()
      playbackContextRef.current = playbackContext
      playbackSourceRef.current  = playbackSource

      // Store in refs for pause/resume
      filePcmRef.current          = pcmFull
      fileOffsetRef.current       = 0
      fileTotalSamplesRef.current = totalSamples
      fileDurationSecRef.current  = durationSec
      fileOnCompleteRef.current   = onComplete

      setFileDuration(durationSec)
      setFileProgress(0)
      setFileElapsed(0)
      setIsCapturing(true)

      const sendNext = () => {
        if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
          stopCapture()
          onComplete?.()
          return
        }
        if (fileOffsetRef.current >= totalSamples) {
          stopCapture()
          onComplete?.()
          return
        }
        const chunk = pcmFull.slice(fileOffsetRef.current, fileOffsetRef.current + BUFFER_SIZE)
        wsRef.current.send(new Float32Array(chunk).buffer)
        fileOffsetRef.current += BUFFER_SIZE
        const elapsed = Math.min(fileOffsetRef.current / TARGET_RATE, durationSec)
        setFileElapsed(elapsed)
        setFileProgress(elapsed / durationSec)
        fileTimerRef.current = setTimeout(sendNext, (BUFFER_SIZE / TARGET_RATE) * 1000)
      }

      sendNext()
    } catch (err) {
      setMicError(err instanceof Error ? err.message : 'File audio error')
      stopCapture()
      onComplete?.()
    }
  }, [connectWS, stopCapture])

  return {
    isCapturing,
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
    startCapture,
    startFileCapture,
    stopCapture,
    pauseCapture,
    resumeCapture,
  }
}
