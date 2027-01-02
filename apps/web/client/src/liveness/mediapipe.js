/**
 * Lazy MediaPipe Face Landmarker loader (M2-08).
 *
 * All assets are vendored locally under public/mediapipe/ and public/models/
 * (no CDN / external network at runtime). The heavy @mediapipe/tasks-vision
 * bundle is loaded dynamically only when a student starts the liveness check.
 */

export const WASM_PATH = '/mediapipe/wasm';
export const MODEL_PATH = '/models/face_landmarker.task';

let tasksModulePromise = null;
let landmarkerPromise = null;

async function getTasksModule() {
  if (!tasksModulePromise) {
    tasksModulePromise = import('@mediapipe/tasks-vision');
  }
  return tasksModulePromise;
}

async function createLandmarker(delegate) {
  const { FaceLandmarker, FilesetResolver } = await getTasksModule();
  const vision = await FilesetResolver.forVisionTasks(WASM_PATH);
  return FaceLandmarker.createFromOptions(vision, {
    baseOptions: {
      modelAssetPath: MODEL_PATH,
      delegate,
    },
    runningMode: 'VIDEO',
    numFaces: 2,
    minFaceDetectionConfidence: 0.5,
    minFacePresenceConfidence: 0.5,
    minTrackingConfidence: 0.5,
    outputFaceBlendshapes: false,
  });
}

/**
 * Software WebGL renderers (SwiftShader/llvmpipe) accept the MediaPipe GPU
 * delegate but run it an order of magnitude slower than CPU (measured ~6.6 vs
 * ~17.5 FPS in M3 headless validation), so they should skip the GPU attempt.
 */
export function isSoftwareRendererName(name) {
  return /swiftshader|llvmpipe|softpipe|software|basic render/i.test(String(name ?? ''));
}

function prefersCpuDelegate() {
  if (typeof document === 'undefined') return false;
  try {
    const canvas = document.createElement('canvas');
    const gl = canvas.getContext('webgl2') || canvas.getContext('webgl');
    if (!gl) return true;
    const debugInfo = gl.getExtension('WEBGL_debug_renderer_info');
    const renderer = debugInfo
      ? gl.getParameter(debugInfo.UNMASKED_RENDERER_WEBGL)
      : gl.getParameter(gl.RENDERER);
    gl.getExtension('WEBGL_lose_context')?.loseContext();
    return isSoftwareRendererName(renderer);
  } catch {
    return false;
  }
}

/**
 * Load (or reuse) the Face Landmarker. Prefers the GPU delegate on hardware
 * renderers and falls back to CPU when WebGL/GPU is unavailable or software
 * rendered. The landmarker is shared across attempts and explicitly closed
 * when the page unmounts.
 */
export async function loadFaceLandmarker() {
  if (!landmarkerPromise) {
    landmarkerPromise = (async () => {
      if (!prefersCpuDelegate()) {
        try {
          return await createLandmarker('GPU');
        } catch {
          // Fall through to the CPU delegate.
        }
      }
      return createLandmarker('CPU');
    })();
    landmarkerPromise.catch(() => {
      // Allow a later retry if loading failed (e.g. transient asset fetch).
      landmarkerPromise = null;
    });
  }
  return landmarkerPromise;
}

export async function closeFaceLandmarker() {
  const pending = landmarkerPromise;
  landmarkerPromise = null;
  if (!pending) return;
  try {
    const landmarker = await pending;
    landmarker.close?.();
  } catch {
    // Load failed; nothing to close.
  }
}
