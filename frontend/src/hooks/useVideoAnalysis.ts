import { useState, useEffect, useRef } from 'react';
import {
  uploadVideo,
  startAnalysis,
  getAnalysisProgress,
  getVideoAnalytics,
  getExportUrl
} from '../services/api';
import type { VideoMetadata, VideoProgress, VideoAnalytics } from '../types/dashboard';

export type WorkflowStatus = 'idle' | 'uploading' | 'uploaded' | 'processing' | 'completed' | 'failed';

export const useVideoAnalysis = () => {
  const [status, setStatus] = useState<WorkflowStatus>('idle');
  const [uploadProgress, setUploadProgress] = useState(0);
  const [metadata, setMetadata] = useState<VideoMetadata | null>(null);
  const [progress, setProgress] = useState<VideoProgress | null>(null);
  const [analytics, setAnalytics] = useState<VideoAnalytics | null>(null);
  const [error, setError] = useState<string | null>(null);

  const pollIntervalRef = useRef<number | null>(null);

  // Clean up polling on unmount
  useEffect(() => {
    return () => {
      if (pollIntervalRef.current) {
        clearInterval(pollIntervalRef.current);
      }
    };
  }, []);

  const handleUpload = async (file: File, analysisMode: string = "all", targetDirection: string = "") => {
    try {
      setStatus('uploading');
      setUploadProgress(0);
      setError(null);
      setMetadata(null);
      setProgress(null);
      setAnalytics(null);

      const meta = await uploadVideo(file, analysisMode, targetDirection, (progressEvent) => {
        const percent = Math.round((progressEvent.loaded * 100) / (progressEvent.total || 1));
        setUploadProgress(percent);
      });

      setMetadata(meta);
      setStatus('uploaded');
    } catch (err: any) {
      console.error('Upload failed:', err);
      setError(err?.message || 'Failed to upload video file.');
      setStatus('failed');
    }
  };

  const handleStartAnalysis = async () => {
    if (!metadata) return;

    try {
      setStatus('processing');
      setError(null);

      await startAnalysis(metadata.video_id);

      // Start polling progress
      pollProgress(metadata.video_id);
    } catch (err: any) {
      console.error('Starting analysis failed:', err);
      setError(err?.message || 'Failed to initiate video analysis.');
      setStatus('failed');
    }
  };

  const pollProgress = (videoId: string) => {
    if (pollIntervalRef.current) {
      clearInterval(pollIntervalRef.current);
    }

    const fetchProgress = async () => {
      try {
        const prog = await getAnalysisProgress(videoId);
        setProgress(prog);

        if (prog.status === 'completed') {
          if (pollIntervalRef.current) {
            clearInterval(pollIntervalRef.current);
          }
          setStatus('completed');
          // Fetch final analytics
          const results = await getVideoAnalytics(videoId);
          setAnalytics(results);
        } else if (prog.status === 'failed') {
          if (pollIntervalRef.current) {
            clearInterval(pollIntervalRef.current);
          }
          setStatus('failed');
          setError(prog.error || 'Video analysis failed.');
        }
      } catch (err: any) {
        console.error('Polling progress failed:', err);
        // We don't fail immediately to be resilient to network blips
      }
    };

    // Run first fetch immediately
    fetchProgress();

    // Poll every 1.5 seconds
    pollIntervalRef.current = window.setInterval(fetchProgress, 1500);
  };

  const handleExport = (format: 'csv' | 'excel' | 'pdf') => {
    if (!metadata) return;
    const url = getExportUrl(format, metadata.video_id);
    window.open(url, '_blank');
  };

  const handleReset = () => {
    if (pollIntervalRef.current) {
      clearInterval(pollIntervalRef.current);
    }
    setStatus('idle');
    setUploadProgress(0);
    setMetadata(null);
    setProgress(null);
    setAnalytics(null);
    setError(null);
  };

  return {
    status,
    uploadProgress,
    metadata,
    progress,
    analytics,
    error,
    handleUpload,
    handleStartAnalysis,
    handleExport,
    handleReset
  };
};
