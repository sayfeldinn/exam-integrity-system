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
 * Load (or reuse) the Face Landmarker. Prefers the GPU delegate and falls back
 * to CPU when WebGL/GPU is unavailable. The landmarker is shared across
 * attempts and explicitly closed when the page unmounts.
 */
export async function loadFaceLandmarker() {
  if (!landmarkerPromise) {
    landmarkerPromise = (async () => {
      try {
        return await createLandmarker('GPU');
      } catch {
        return await createLandmarker('CPU');
      }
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
