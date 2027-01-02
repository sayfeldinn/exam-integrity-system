/**
 * Capture one JPEG frame from the live exam camera stream (M3-08).
 * The frame stays in browser memory and is uploaded once for embedding.
 */
export function captureFrameBlob(video, quality = 0.9) {
  const width = video?.videoWidth || 640;
  const height = video?.videoHeight || 480;
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext('2d');
  if (!context) return Promise.reject(new Error('canvas_unavailable'));
  context.drawImage(video, 0, 0, width, height);
  return new Promise((resolve, reject) => {
    canvas.toBlob(
      (blob) => {
        if (blob) resolve(blob);
        else reject(new Error('frame_capture_failed'));
      },
      'image/jpeg',
      quality,
    );
  });
}
