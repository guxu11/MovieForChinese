import { useState, useEffect, useCallback } from 'react';
import { Upload, FileVideo, CheckCircle, XCircle, Clock, Download, Trash2, Play, Languages } from 'lucide-react';

interface Job {
  job_id: string;
  status: string;
  progress: number;
  message: string;
  output_files: string[] | null;
  error: string | null;
  filename: string;
  detected_language?: string;
}

interface HealthStatus {
  status: string;
  ffmpeg: boolean;
  whisper: boolean;
  glm_configured: boolean;
}

function App() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [activeTab, setActiveTab] = useState<'upload' | 'local'>('upload');
  const [isDragging, setIsDragging] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [filePath, setFilePath] = useState('');
  const [targetLanguage, setTargetLanguage] = useState('zh');
  const [translate, setTranslate] = useState(true);
  const [modelSize, setModelSize] = useState('base');
  const [isSubmitting, setIsSubmitting] = useState(false);

  const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:8000';

  useEffect(() => {
    checkHealth();
    loadJobs();
    const interval = setInterval(loadJobs, 3000);
    return () => clearInterval(interval);
  }, []);

  const checkHealth = async () => {
    try {
      const res = await fetch(`${API_BASE}/health`);
      const data = await res.json();
      setHealth(data);
    } catch (error) {
      console.error('Health check failed:', error);
    }
  };

  const loadJobs = async () => {
    try {
      const res = await fetch(`${API_BASE}/api/jobs`);
      const data = await res.json();
      setJobs(data.jobs.reverse());
    } catch (error) {
      console.error('Failed to load jobs:', error);
    }
  };

  const handleDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    const files = Array.from(e.dataTransfer.files);
    if (files.length > 0 && files[0].type.startsWith('video/') || files[0].type.startsWith('audio/')) {
      setSelectedFile(files[0]);
    }
  }, []);

  const handleDragOver = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(true);
  }, []);

  const handleDragLeave = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
  }, []);

  const handleSubmitUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFile) return;

    setIsSubmitting(true);
    const formData = new FormData();
    formData.append('file', selectedFile);
    formData.append('target_language', targetLanguage);
    formData.append('translate', String(translate));
    formData.append('model_size', modelSize);

    try {
      const res = await fetch(`${API_BASE}/api/upload`, {
        method: 'POST',
        body: formData,
      });
      const data = await res.json();
      if (res.ok) {
        loadJobs();
        setSelectedFile(null);
      } else {
        alert('Error: ' + data.detail);
      }
    } catch (error) {
      alert('Error: ' + (error as Error).message);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSubmitLocal = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!filePath) return;

    setIsSubmitting(true);
    const formData = new FormData();
    formData.append('file_path', filePath);
    formData.append('target_language', targetLanguage);
    formData.append('translate', String(translate));
    formData.append('model_size', modelSize);

    try {
      const res = await fetch(`${API_BASE}/api/process-local`, {
        method: 'POST',
        body: formData,
      });
      const data = await res.json();
      if (res.ok) {
        loadJobs();
        setFilePath('');
      } else {
        alert('Error: ' + data.detail);
      }
    } catch (error) {
      alert('Error: ' + (error as Error).message);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleDownload = (jobId: string, fileType: string) => {
    window.open(`${API_BASE}/api/download/${jobId}/${fileType}`, '_blank');
  };

  const handlePreview = (jobId: string) => {
    window.open(`${API_BASE}/api/preview/${jobId}`, '_blank');
  };

  const handleDelete = async (jobId: string) => {
    if (!confirm('Delete this job?')) return;
    try {
      const res = await fetch(`${API_BASE}/api/jobs/${jobId}`, { method: 'DELETE' });
      if (res.ok) {
        loadJobs();
      }
    } catch (error) {
      alert('Error: ' + (error as Error).message);
    }
  };

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'completed': return 'bg-green-500/20 text-green-400 border-green-500';
      case 'processing': return 'bg-blue-500/20 text-blue-400 border-blue-500';
      case 'failed': return 'bg-red-500/20 text-red-400 border-red-500';
      default: return 'bg-yellow-500/20 text-yellow-400 border-yellow-500';
    }
  };

  const getStatusIcon = (status: string) => {
    switch (status) {
      case 'completed': return <CheckCircle className="w-4 h-4" />;
      case 'failed': return <XCircle className="w-4 h-4" />;
      default: return <Clock className="w-4 h-4" />;
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-dark to-darker text-white p-4 md:p-8">
      <div className="max-w-5xl mx-auto">
        <header className="text-center mb-8">
          <h1 className="text-4xl md:text-5xl font-bold text-primary mb-2">
            🎬 Movie Subtitle Platform
          </h1>
          <p className="text-gray-400 text-lg">
            Transcribe and translate movie subtitles with AI
          </p>
        </header>

        {health && (
          <div className="space-y-2 mb-6">
            <div className={`p-4 rounded-lg border ${health.ffmpeg ? 'bg-green-500/20 border-green-500 text-green-400' : 'bg-red-500/20 border-red-500 text-red-400'}`}>
              {health.ffmpeg ? '✅ FFmpeg is installed and ready' : '❌ FFmpeg not found'}
            </div>
            <div className={`p-4 rounded-lg border ${health.whisper ? 'bg-green-500/20 border-green-500 text-green-400' : 'bg-red-500/20 border-red-500 text-red-400'}`}>
              {health.whisper ? '✅ Whisper.cpp is installed and ready' : '❌ Whisper.cpp not found'}
            </div>
            <div className={`p-4 rounded-lg border ${health.glm_configured ? 'bg-green-500/20 border-green-500 text-green-400' : 'bg-yellow-500/20 border-yellow-500 text-yellow-400'}`}>
              {health.glm_configured ? '✅ GLM API is configured' : '⚠️ GLM API not configured (translation disabled)'}
            </div>
          </div>
        )}

        <div className="bg-white/5 backdrop-blur-lg rounded-xl border border-white/10 p-6 mb-6">
          <div className="flex gap-2 mb-6">
            <button
              onClick={() => setActiveTab('upload')}
              className={`flex-1 py-3 px-4 rounded-lg font-semibold transition-all ${
                activeTab === 'upload'
                  ? 'bg-primary text-dark'
                  : 'bg-white/10 hover:bg-white/20'
              }`}
            >
              <Upload className="w-5 h-5 inline mr-2" />
              Upload File
            </button>
            <button
              onClick={() => setActiveTab('local')}
              className={`flex-1 py-3 px-4 rounded-lg font-semibold transition-all ${
                activeTab === 'local'
                  ? 'bg-primary text-dark'
                  : 'bg-white/10 hover:bg-white/20'
              }`}
            >
              <FileVideo className="w-5 h-5 inline mr-2" />
              Local Path
            </button>
          </div>

          {activeTab === 'upload' ? (
            <form onSubmit={handleSubmitUpload}>
              <div
                onDrop={handleDrop}
                onDragOver={handleDragOver}
                onDragLeave={handleDragLeave}
                className={`border-2 border-dashed rounded-lg p-8 text-center transition-all mb-6 ${
                  isDragging
                    ? 'border-primary bg-primary/10'
                    : 'border-white/20 hover:border-primary/50'
                }`}
              >
                <input
                  type="file"
                  accept=".mp4,.mkv,.avi,.mov,.wmv,.flv,.webm,.mp3,.wav,.m4a,.flac,.aac,.ogg"
                  onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
                  className="hidden"
                  id="file-input"
                />
                <label
                  htmlFor="file-input"
                  className="cursor-pointer block"
                >
                  <Upload className="w-16 h-16 mx-auto mb-4 text-gray-400" />
                  {selectedFile ? (
                    <p className="text-xl font-semibold text-primary">{selectedFile.name}</p>
                  ) : (
                    <>
                      <p className="text-xl font-semibold mb-2">Drop your file here</p>
                      <p className="text-gray-400">or click to browse</p>
                    </>
                  )}
                </label>
              </div>

              <div className="grid md:grid-cols-2 gap-4 mb-6">
                <div>
                  <label className="block mb-2 text-sm text-gray-400">Output Language</label>
                  <select
                    value={targetLanguage}
                    onChange={(e) => setTargetLanguage(e.target.value)}
                    className="w-full bg-white/10 border border-white/20 rounded-lg px-4 py-3 focus:outline-none focus:border-primary"
                  >
                    <option value="auto">Auto (Keep Original)</option>
                    <option value="zh">Chinese (中文)</option>
                    <option value="en">English</option>
                    <option value="es">Spanish</option>
                    <option value="fr">French</option>
                    <option value="de">German</option>
                    <option value="ja">Japanese</option>
                    <option value="ko">Korean</option>
                  </select>
                </div>
                <div>
                  <label className="block mb-2 text-sm text-gray-400">Whisper Model</label>
                  <select
                    value={modelSize}
                    onChange={(e) => setModelSize(e.target.value)}
                    className="w-full bg-white/10 border border-white/20 rounded-lg px-4 py-3 focus:outline-none focus:border-primary"
                  >
                    <option value="tiny">Tiny (Fastest)</option>
                    <option value="base">Base (Balanced)</option>
                    <option value="small">Small (Better)</option>
                    <option value="medium">Medium (High Accuracy)</option>
                    <option value="large">Large (Best Accuracy)</option>
                  </select>
                </div>
              </div>

              <label className="flex items-center gap-3 mb-6 cursor-pointer">
                <input
                  type="checkbox"
                  checked={translate}
                  onChange={(e) => setTranslate(e.target.checked)}
                  className="w-5 h-5 rounded border-white/20 text-primary focus:ring-primary"
                />
                <Languages className="w-5 h-5 text-primary" />
                <span>Translate subtitles to target language</span>
              </label>

              <button
                type="submit"
                disabled={!selectedFile || isSubmitting}
                className="w-full bg-gradient-to-r from-primary to-secondary py-4 rounded-lg font-bold text-lg text-dark hover:opacity-90 transition-opacity disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {isSubmitting ? 'Processing...' : 'Process File'}
              </button>
            </form>
          ) : (
            <form onSubmit={handleSubmitLocal}>
              <div className="mb-6">
                <label className="block mb-2 text-sm text-gray-400">Local File Path</label>
                <input
                  type="text"
                  value={filePath}
                  onChange={(e) => setFilePath(e.target.value)}
                  placeholder="/path/to/your/video.mp4"
                  className="w-full bg-white/10 border border-white/20 rounded-lg px-4 py-3 focus:outline-none focus:border-primary"
                  required
                />
              </div>

              <div className="grid md:grid-cols-2 gap-4 mb-6">
                <div>
                  <label className="block mb-2 text-sm text-gray-400">Output Language</label>
                  <select
                    value={targetLanguage}
                    onChange={(e) => setTargetLanguage(e.target.value)}
                    className="w-full bg-white/10 border border-white/20 rounded-lg px-4 py-3 focus:outline-none focus:border-primary"
                  >
                    <option value="auto">Auto (Keep Original)</option>
                    <option value="zh">Chinese (中文)</option>
                    <option value="en">English</option>
                    <option value="es">Spanish</option>
                    <option value="fr">French</option>
                    <option value="de">German</option>
                    <option value="ja">Japanese</option>
                    <option value="ko">Korean</option>
                  </select>
                </div>
                <div>
                  <label className="block mb-2 text-sm text-gray-400">Whisper Model</label>
                  <select
                    value={modelSize}
                    onChange={(e) => setModelSize(e.target.value)}
                    className="w-full bg-white/10 border border-white/20 rounded-lg px-4 py-3 focus:outline-none focus:border-primary"
                  >
                    <option value="tiny">Tiny (Fastest)</option>
                    <option value="base">Base (Balanced)</option>
                    <option value="small">Small (Better)</option>
                    <option value="medium">Medium (High Accuracy)</option>
                    <option value="large">Large (Best Accuracy)</option>
                  </select>
                </div>
              </div>

              <label className="flex items-center gap-3 mb-6 cursor-pointer">
                <input
                  type="checkbox"
                  checked={translate}
                  onChange={(e) => setTranslate(e.target.checked)}
                  className="w-5 h-5 rounded border-white/20 text-primary focus:ring-primary"
                />
                <Languages className="w-5 h-5 text-primary" />
                <span>Translate subtitles to target language</span>
              </label>

              <button
                type="submit"
                disabled={!filePath || isSubmitting}
                className="w-full bg-gradient-to-r from-primary to-secondary py-4 rounded-lg font-bold text-lg text-dark hover:opacity-90 transition-opacity disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {isSubmitting ? 'Processing...' : 'Process File'}
              </button>
            </form>
          )}
        </div>

        <div className="bg-white/5 backdrop-blur-lg rounded-xl border border-white/10 p-6">
          <h2 className="text-2xl font-bold mb-4 text-primary">Processing Jobs</h2>

          {jobs.length === 0 ? (
            <p className="text-center text-gray-400 py-12">No jobs yet. Upload a file to get started!</p>
          ) : (
            <div className="space-y-4">
              {jobs.map((job) => (
                <div key={job.job_id} className="bg-white/5 rounded-lg p-4 border border-white/10">
                  <div className="flex justify-between items-start mb-3">
                    <div>
                      <p className="font-mono text-primary text-sm mb-1">{job.job_id}</p>
                      <p className="text-sm text-gray-400">{job.filename}</p>
                    </div>
                    <span className={`inline-flex items-center gap-1 px-3 py-1 rounded-full text-xs font-semibold border ${getStatusColor(job.status)}`}>
                      {getStatusIcon(job.status)}
                      {job.status.toUpperCase()}
                    </span>
                  </div>

                  {job.detected_language && (
                    <p className="text-xs text-gray-400 mb-2">Detected: {job.detected_language}</p>
                  )}

                  <div className="mb-3">
                    <div className="flex justify-between text-xs text-gray-400 mb-1">
                      <span>{job.message}</span>
                      <span>{job.progress}%</span>
                    </div>
                    <div className="w-full bg-white/10 rounded-full h-2">
                      <div
                        className="bg-gradient-to-r from-primary to-secondary h-2 rounded-full transition-all duration-300"
                        style={{ width: `${job.progress}%` }}
                      />
                    </div>
                  </div>

                  {job.status === 'completed' && (
                    <div className="flex flex-wrap gap-2">
                      <button
                        onClick={() => handleDownload(job.job_id, 'srt')}
                        className="flex items-center gap-2 px-3 py-2 bg-green-500/20 text-green-400 rounded-lg hover:bg-green-500/30 transition-colors text-sm font-semibold"
                      >
                        <Download className="w-4 h-4" />
                        SRT
                      </button>
                      <button
                        onClick={() => handleDownload(job.job_id, 'vtt')}
                        className="flex items-center gap-2 px-3 py-2 bg-green-500/20 text-green-400 rounded-lg hover:bg-green-500/30 transition-colors text-sm font-semibold"
                      >
                        <Download className="w-4 h-4" />
                        VTT
                      </button>
                      <button
                        onClick={() => handlePreview(job.job_id)}
                        className="flex items-center gap-2 px-3 py-2 bg-blue-500/20 text-blue-400 rounded-lg hover:bg-blue-500/30 transition-colors text-sm font-semibold"
                      >
                        <Play className="w-4 h-4" />
                        Preview Video
                      </button>
                      <button
                        onClick={() => handleDownload(job.job_id, 'video')}
                        className="flex items-center gap-2 px-3 py-2 bg-purple-500/20 text-purple-400 rounded-lg hover:bg-purple-500/30 transition-colors text-sm font-semibold"
                      >
                        <Download className="w-4 h-4" />
                        Video
                      </button>
                      <button
                        onClick={() => handleDelete(job.job_id)}
                        className="flex items-center gap-2 px-3 py-2 bg-red-500/20 text-red-400 rounded-lg hover:bg-red-500/30 transition-colors text-sm font-semibold ml-auto"
                      >
                        <Trash2 className="w-4 h-4" />
                        Delete
                      </button>
                    </div>
                  )}

                  {job.status === 'failed' && (
                    <div className="flex gap-2">
                      <p className="text-red-400 text-sm flex-1">{job.error}</p>
                      <button
                        onClick={() => handleDelete(job.job_id)}
                        className="flex items-center gap-2 px-3 py-2 bg-red-500/20 text-red-400 rounded-lg hover:bg-red-500/30 transition-colors text-sm font-semibold"
                      >
                        <Trash2 className="w-4 h-4" />
                        Delete
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export default App;
