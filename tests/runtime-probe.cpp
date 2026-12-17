// Synthetic public build qualification. No external model or media.
#include <onnxruntime_cxx_api.h>
#include <algorithm>
#include <array>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

static void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

static void probe(Ort::Env& env, const char* model, const char* prefix,
                  bool xnnpack, bool convolution) {
    Ort::SessionOptions options;
    options.SetIntraOpNumThreads(1);
    options.SetInterOpNumThreads(1);
    options.AddConfigEntry("session.intra_op.allow_spinning", "0");
    options.EnableProfiling(prefix);
    if (xnnpack) options.AppendExecutionProvider("XNNPACK", {{"intra_op_num_threads", "1"}});
    Ort::Session session(env, model, options);
    std::vector<float> data = convolution
        ? std::vector<float>{1,2,3,4,5,6,7,8,9}
        : std::vector<float>{1.25f,-2.5f};
    const std::vector<int64_t> shape = convolution
        ? std::vector<int64_t>{1,1,3,3} : std::vector<int64_t>{2};
    const std::vector<int64_t> expected_shape = convolution
        ? std::vector<int64_t>{1,1,2,2} : std::vector<int64_t>{2};
    const std::vector<float> expected = convolution
        ? std::vector<float>{6,8,12,14} : data;
    auto memory = Ort::MemoryInfo::CreateCpu(OrtArenaAllocator, OrtMemTypeDefault);
    auto input = Ort::Value::CreateTensor<float>(memory, data.data(), data.size(), shape.data(), shape.size());
    const char* inputs[] = {"x"};
    const char* outputs[] = {"y"};
    auto result = session.Run(Ort::RunOptions{nullptr}, inputs, &input, 1, outputs, 1);
    check(result.size() == 1, "Wrong output count");
    auto info = result[0].GetTensorTypeAndShapeInfo();
    check(info.GetShape() == expected_shape, "Wrong output shape");
    check(info.GetElementCount() == expected.size(), "Wrong output length");
    const auto* actual = result[0].GetTensorData<float>();
    check(std::equal(expected.begin(), expected.end(), actual), "Wrong FP32 output");
    Ort::AllocatorWithDefaultOptions allocator;
    auto trace = session.EndProfilingAllocated(allocator);
    std::cout << prefix << ": " << trace.get() << '\n';
}

int main(int argc, char** argv) {
    try {
        check(argc == 3, "Usage: probe identity.onnx conv.onnx");
        check(Ort::GetVersionString() == "1.31.0", "Wrong ORT version");
        check(Ort::GetBuildInfoString().find("402979a") != std::string::npos, "Wrong ORT commit");
        auto providers = Ort::GetAvailableProviders();
        std::sort(providers.begin(), providers.end());
        check(providers == std::vector<std::string>{"CPUExecutionProvider", "XnnpackExecutionProvider"},
              "Wrong execution providers");
        Ort::Env env(ORT_LOGGING_LEVEL_WARNING, "public-ort-probe");
        probe(env, argv[1], "identity-cpu", false, false);
        probe(env, argv[2], "conv-cpu", false, true);
        probe(env, argv[2], "conv-xnnpack", true, true);
        std::cout << "SYNTHETIC_FP32_PASS\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
