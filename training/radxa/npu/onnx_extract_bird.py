# Prune bird YOLO26 ONNX to 6-head outputs (Radxa YOLO26 NPU postprocess).
# Run from convert_model/python/ after copying bird_yolo26s_5.onnx here.
import onnx

INPUT = "./bird_yolo26s_5.onnx"
OUTPUT = "../bird_yolo26s_5_6head.onnx"
OUTPUTS = [
    "/model.23/Reshape_output_0",
    "/model.23/Reshape_1_output_0",
    "/model.23/Reshape_2_output_0",
    "/model.23/Reshape_3_output_0",
    "/model.23/Reshape_4_output_0",
    "/model.23/Reshape_5_output_0",
]

onnx.utils.extract_model(INPUT, OUTPUT, ["images"], OUTPUTS)
print(f"Wrote {OUTPUT}")
