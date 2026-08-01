#!/usr/bin/env python3
"""Add --server mode to bird_yolo26s_5/main.cpp (Phase 2b-a).

Keeps VIPLite network loaded; reads INFER <path> on stdin until QUIT.
"""
from __future__ import annotations

import sys
from pathlib import Path

MARKER = "AXONYX_SERVER_MODE"

INCLUDES = """
#include <string>
#include <iostream>
"""

SERVER_VAR = "    int server_mode = 0;\n"

SERVER_ARG = """        else if (!strcmp(argv[i], "--server")) {
            server_mode = 1;
        }
"""

VALIDATION_OLD = """    if (model_file == nullptr)
        return -1;"""

VALIDATION_NEW = """    if (model_file == nullptr)
        return -1;
    if (!server_mode && input_file == nullptr) {
        printf("missing -i input_path (or use --server)\\n");
        return -1;
    }"""

INFER_BLOCK = r"""
    TimeBegin(NETWORK_PREPROCESS);

    // input jpg file
    void *input_buffer_ptr = nullptr;
    unsigned int input_buffer_size = 0;
    yolo26.get_network_input_buff_info(0, &input_buffer_ptr, &input_buffer_size);

    printf("buffer ptr: %p, buffer size: %d \n", input_buffer_ptr, input_buffer_size);

    yolo26_preprocess(input_file, input_buffer_ptr, input_buffer_size);


    TimeEnd(NETWORK_PREPROCESS);
//    printf("feed input cost: %lu us.\n", (unsigned long)TimeGet(NETWORK_PREPROCESS));


    // create yolo26 output buffer
    int output_cnt = yolo26.get_output_cnt();     // network output count

    float **output_data = new float*[output_cnt]();

#if !USE_FP_NO_COPY
    for (int i = 0; i < output_cnt; i++)
        output_data[i] = new float[yolo26.m_output_data_len[i]];
#endif

    i = network_id;
    /* run network */
    TimeBegin(NETWORK_LOOP);
    while (count < loop_count) {
        count++;

        printf("network: %d, loop count: %d\n", i, count);
        status = yolo26.network_input_output_set();
        if (status != 0) {
            printf("set network input/output %d failed.\n", i);
            return -1;
        }

        #if defined (__linux__)
        TimeBegin(NETWORK_RUN);
        #endif

        status = yolo26.network_run();
        if (status != 0) {
            printf("fail to run network, status=%d, network_id=%d\n", status, i);
            return -2;
        }

        #if defined (__linux__)
        TimeEnd(NETWORK_RUN);
        printf("run time for this network %d: %lu us.\n", i, (unsigned long)TimeGet(NETWORK_RUN));
        #endif

        total_infer_time += (unsigned long)TimeGet(NETWORK_RUN);

#if !USE_FP_NO_COPY
        yolo26.get_output(output_data);
#else
        output_info_s outputs_info[output_cnt];  // output number  6
        yolo26.get_output_fp_nocopy(outputs_info);

        for (int t = 0; t < yolo26.get_output_cnt(); t++) {
            printf("output %d, ptr %p, size %d.\n", t, outputs_info[t].ptr, outputs_info[t].length);

            output_data[t] = outputs_info[t].ptr;   // use
        }
#endif

        yolo26_postprocess(input_file, output_data);
    }
    TimeEnd(NETWORK_LOOP);
"""

INFER_BLOCK_SERVER = r"""
    // AXONYX_SERVER_MODE — persistent infer loop
    void *input_buffer_ptr = nullptr;
    unsigned int input_buffer_size = 0;
    yolo26.get_network_input_buff_info(0, &input_buffer_ptr, &input_buffer_size);
    printf("buffer ptr: %p, buffer size: %d \n", input_buffer_ptr, input_buffer_size);

    int output_cnt = yolo26.get_output_cnt();
    float **output_data = new float*[output_cnt]();
#if !USE_FP_NO_COPY
    for (int oi = 0; oi < output_cnt; oi++)
        output_data[oi] = new float[yolo26.m_output_data_len[oi]];
#endif
    i = network_id;

    if (server_mode) {
        std::cerr << "AXONYX_READY nb=" << model_file << std::endl;
        std::string line;
        while (std::getline(std::cin, line)) {
            if (line.empty()) continue;
            if (line == "QUIT" || line == "quit") break;
            if (line.rfind("INFER ", 0) != 0) continue;
            std::string path = line.substr(6);
            while (!path.empty() && (path.back() == '\r' || path.back() == ' ')) path.pop_back();
            if (path.empty()) continue;

            TimeBegin(NETWORK_PREPROCESS);
            yolo26_preprocess(path.c_str(), input_buffer_ptr, input_buffer_size);
            TimeEnd(NETWORK_PREPROCESS);

            printf("network: %d, loop count: 1\n", i);
            status = yolo26.network_input_output_set();
            if (status != 0) {
                printf("set network input/output %d failed.\n", i);
                std::cout << "AXONYX_OK" << std::endl << std::flush;
                continue;
            }
#if defined (__linux__)
            TimeBegin(NETWORK_RUN);
#endif
            status = yolo26.network_run();
#if defined (__linux__)
            TimeEnd(NETWORK_RUN);
            printf("run time for this network %d: %lu us.\n", i, (unsigned long)TimeGet(NETWORK_RUN));
#endif
            if (status != 0) {
                printf("fail to run network, status=%d, network_id=%d\n", status, i);
                std::cout << "AXONYX_OK" << std::endl << std::flush;
                continue;
            }
#if !USE_FP_NO_COPY
            yolo26.get_output(output_data);
#else
            output_info_s outputs_info[output_cnt];
            yolo26.get_output_fp_nocopy(outputs_info);
            for (int t = 0; t < yolo26.get_output_cnt(); t++)
                output_data[t] = outputs_info[t].ptr;
#endif
            yolo26_postprocess(path.c_str(), output_data);
            std::cout << "AXONYX_OK" << std::endl << std::flush;
        }
        TimeBegin(NETWORK_LOOP);
        TimeEnd(NETWORK_LOOP);
    } else {
        TimeBegin(NETWORK_PREPROCESS);
        yolo26_preprocess(input_file, input_buffer_ptr, input_buffer_size);
        TimeEnd(NETWORK_PREPROCESS);

        TimeBegin(NETWORK_LOOP);
        while (count < loop_count) {
            count++;
            printf("network: %d, loop count: %d\n", i, count);
            status = yolo26.network_input_output_set();
            if (status != 0) {
                printf("set network input/output %d failed.\n", i);
                return -1;
            }
#if defined (__linux__)
            TimeBegin(NETWORK_RUN);
#endif
            status = yolo26.network_run();
            if (status != 0) {
                printf("fail to run network, status=%d, network_id=%d\n", status, i);
                return -2;
            }
#if defined (__linux__)
            TimeEnd(NETWORK_RUN);
            printf("run time for this network %d: %lu us.\n", i, (unsigned long)TimeGet(NETWORK_RUN));
#endif
            total_infer_time += (unsigned long)TimeGet(NETWORK_RUN);
#if !USE_FP_NO_COPY
            yolo26.get_output(output_data);
#else
            output_info_s outputs_info[output_cnt];
            yolo26.get_output_fp_nocopy(outputs_info);
            for (int t = 0; t < yolo26.get_output_cnt(); t++) {
                printf("output %d, ptr %p, size %d.\n", t, outputs_info[t].ptr, outputs_info[t].length);
                output_data[t] = outputs_info[t].ptr;
            }
#endif
            yolo26_postprocess(input_file, output_data);
        }
        TimeEnd(NETWORK_LOOP);
    }
"""


def main() -> int:
    bird = Path(sys.argv[1] if len(sys.argv) > 1 else Path.home() / "axonyx-npu/bird_yolo26s_5")
    main_cpp = bird / "main.cpp"
    if not main_cpp.is_file():
        print(f"Missing {main_cpp}")
        return 1

    text = main_cpp.read_text(encoding="utf-8", errors="replace")
    if MARKER in text:
        print(f"Already patched: {main_cpp}")
        return 0

    if "#include <string>" not in text:
        text = text.replace("#include <string.h>", "#include <string.h>" + INCLUDES, 1)

    text = text.replace(
        "    unsigned int malloc_mbyte = 10;\n",
        "    unsigned int malloc_mbyte = 10;\n" + SERVER_VAR,
        1,
    )

    if SERVER_ARG.strip() not in text:
        text = text.replace(
            '        else if (!strcmp(argv[i], "-h")) {',
            SERVER_ARG + '        else if (!strcmp(argv[i], "-h")) {',
            1,
        )

    if VALIDATION_OLD in text and VALIDATION_NEW not in text:
        text = text.replace(VALIDATION_OLD, VALIDATION_NEW, 1)

    if INFER_BLOCK not in text:
        print("Could not find infer block — main.cpp layout changed?")
        return 1

    text = text.replace(INFER_BLOCK, INFER_BLOCK_SERVER, 1)
    text = text.replace(
        "    // create yolo26 output buffer",
        f"    // {MARKER}\n    // create yolo26 output buffer",
        1,
    )

    main_cpp.write_text(text, encoding="utf-8")
    print(f"Patched {main_cpp} with --server mode ({MARKER})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
