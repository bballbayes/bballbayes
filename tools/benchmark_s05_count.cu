// CPU/GPU parity and throughput for a batched S05 count-normalizer gradient.
#include "../scripts/s05_count_kernel.h"

#include <cuda_runtime.h>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <ctime>

namespace {

struct Rates {
    double home, away;
};

void check(cudaError_t status) {
    if (status != cudaSuccess) {
        std::fprintf(stderr, "CUDA: %s\n", cudaGetErrorString(status));
        std::exit(EXIT_FAILURE);
    }
}

__global__ void evaluate(const Rates* input, s05::CountAdjustment* output, std::size_t count) {
    const std::size_t i = blockDim.x * blockIdx.x + threadIdx.x;
    if (i < count) output[i] = s05::count_adjustment(input[i].home, input[i].away);
}

double scaled_error(double a, double b) {
    return fabs(a - b) / fmax(1.0, fabs(a));
}

double milliseconds() {
    timespec time{};
    clock_gettime(CLOCK_MONOTONIC, &time);
    return 1000.0 * time.tv_sec + time.tv_nsec / 1e6;
}

} // namespace

int main() {
    constexpr std::size_t count = 1 << 20;
    constexpr int repeats = 5;
    auto* input = new Rates[count];
    auto* gpu = new s05::CountAdjustment[count];
    auto* cpu = new s05::CountAdjustment[count];
    for (std::size_t i = 0; i < count; ++i) {
        input[i] = {40.0 + (i * 17 % 5000) / 100.0, 40.0 + (i * 37 % 5000) / 100.0};
    }
    input[0] = {0.001, 0.002};
    input[1] = {25.1, 25.1};
    input[2] = {24.9, 24.9};

    const auto cpu_start = milliseconds();
    for (int round = 0; round < repeats; ++round) {
        for (std::size_t i = 0; i < count; ++i)
            cpu[i] = s05::count_adjustment(input[i].home, input[i].away);
    }
    double cpu_ms = (milliseconds() - cpu_start) / repeats;

    const auto context_start = milliseconds();
    Rates* rates = nullptr;
    s05::CountAdjustment* values = nullptr;
    std::size_t input_bytes = count * sizeof(Rates);
    std::size_t result_bytes = count * sizeof(s05::CountAdjustment);
    check(cudaMalloc(&rates, input_bytes));
    check(cudaMalloc(&values, result_bytes));
    const double context_ms = (milliseconds() - context_start);
    cudaEvent_t begin, end;
    check(cudaEventCreate(&begin));
    check(cudaEventCreate(&end));
    double kernel_ms = 0;
    const auto gpu_start = milliseconds();
    for (int round = 0; round < repeats; ++round) {
        check(cudaMemcpy(rates, input, input_bytes, cudaMemcpyHostToDevice));
        check(cudaEventRecord(begin));
        evaluate<<<(count + 255) / 256, 256>>>(rates, values, count);
        check(cudaGetLastError());
        check(cudaEventRecord(end));
        check(cudaEventSynchronize(end));
        float elapsed = 0;
        check(cudaEventElapsedTime(&elapsed, begin, end));
        kernel_ms += elapsed / repeats;
        check(cudaMemcpy(gpu, values, result_bytes, cudaMemcpyDeviceToHost));
    }
    double e2e_ms = (milliseconds() - gpu_start) / repeats;
    double error = 0;
    for (std::size_t i = 0; i < count; ++i) {
        if (!(std::isfinite(cpu[i].log_normalizer) && std::isfinite(gpu[i].log_normalizer)
              && std::isfinite(cpu[i].home_gradient) && std::isfinite(gpu[i].home_gradient)
              && std::isfinite(cpu[i].away_gradient) && std::isfinite(gpu[i].away_gradient))) {
            std::fprintf(stderr, "Nonfinite count adjustment at row %zu\n", i);
            return EXIT_FAILURE;
        }
        error = fmax(error, scaled_error(cpu[i].log_normalizer, gpu[i].log_normalizer));
        error = fmax(error, scaled_error(cpu[i].home_gradient, gpu[i].home_gradient));
        error = fmax(error, scaled_error(cpu[i].away_gradient, gpu[i].away_gradient));
    }
    std::printf("pairs=%zu repeats=%d cpu_ms=%.3f gpu_context_ms=%.3f gpu_kernel_ms=%.3f gpu_transfer_and_kernel_ms=%.3f bytes=%zu scaled_error=%.17g\n",
        count, repeats, cpu_ms, context_ms, kernel_ms, e2e_ms, input_bytes + result_bytes, error);
    check(cudaFree(values));
    check(cudaFree(rates));
    check(cudaEventDestroy(end));
    check(cudaEventDestroy(begin));
    delete[] input;
    delete[] gpu;
    delete[] cpu;
    return std::isfinite(error) && error <= 1e-8 ? EXIT_SUCCESS : EXIT_FAILURE;
}
