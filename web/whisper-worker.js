// Load the multilingual model only when a recording needs transcription.
let recognizer;
async function load() {
  const { pipeline, env } = await import(
    "https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.7.2/dist/transformers.min.js"
  );
  env.allowLocalModels = false;
  env.backends.onnx.wasm.numThreads = 1;
  return pipeline("automatic-speech-recognition", "onnx-community/whisper-base", {
    dtype: "q8",
    progress_callback(event) {
      if (event.status === "progress" && event.file.endsWith(".onnx")) {
        postMessage({
          status: `Loading Whisper · ${event.file.startsWith("onnx/encoder") ? "encoder" : "decoder"} ${Math.round(event.progress)}%`,
        });
      }
    },
  });
}

onmessage = async ({ data }) => {
  try {
    recognizer ||= await load();
    postMessage({ status: "Transcribing on this device…" });
    const result = await recognizer(data.pcm, {
      ...(data.language === "auto" ? {} : { language: data.language }),
      chunk_length_s: 30,
      stride_length_s: 5,
      task: "transcribe",
    });
    postMessage({ text: result.text.trim() });
  } catch (error) {
    console.error(error.message);
    postMessage({
      error: "Whisper couldn’t run. Check your connection and available memory, then retry in Chrome.",
    });
  }
};
