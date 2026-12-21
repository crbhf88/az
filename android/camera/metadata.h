#pragma once
#include <system/camera_metadata.h>

// Android 13, single fixed-focus 640x480 color sensor.
struct Metadata {
    camera_metadata_t *m = allocate_camera_metadata(128,4096);
    std::vector<int32_t> keys;
    ~Metadata() { free_camera_metadata(m); }
    template<class T> void put(uint32_t tag, const std::vector<T>& data) {
        if (add_camera_metadata_entry(m,tag,data.data(),data.size())) abort();
        keys.push_back(tag);
    }
    void add(uint32_t tag,std::initializer_list<int64_t> values) {
        switch (get_camera_metadata_tag_type(tag)) {
            case TYPE_BYTE: put(tag,std::vector<uint8_t>(values.begin(),values.end())); break;
            case TYPE_INT32: put(tag,std::vector<int32_t>(values.begin(),values.end())); break;
            case TYPE_INT64: put(tag,std::vector<int64_t>(values.begin(),values.end())); break;
            case TYPE_FLOAT: put(tag,std::vector<float>(values.begin(),values.end())); break;
            default: abort();
        }
    }
    void finish(CameraMetadata* result) {
        sort_camera_metadata(m);
        auto& v=result->metadata;
        v.resize(get_camera_metadata_compact_size(m));
        copy_camera_metadata(v.data(),v.size(),m);
    }
    void settings(int intent) {
        add(ANDROID_CONTROL_CAPTURE_INTENT,{intent});
        add(ANDROID_CONTROL_MODE,{1});
        add(ANDROID_CONTROL_AE_MODE,{1});
        add(ANDROID_CONTROL_AE_TARGET_FPS_RANGE,{10,30});
        add(ANDROID_CONTROL_AE_EXPOSURE_COMPENSATION,{0});
        add(ANDROID_CONTROL_AE_ANTIBANDING_MODE,{0});
        add(ANDROID_CONTROL_AE_LOCK,{0});
        add(ANDROID_CONTROL_AE_PRECAPTURE_TRIGGER,{0});
        add(ANDROID_CONTROL_AF_MODE,{0});
        add(ANDROID_CONTROL_AF_TRIGGER,{0});
        add(ANDROID_CONTROL_AWB_MODE,{1});
        add(ANDROID_CONTROL_AWB_LOCK,{0});
        add(ANDROID_CONTROL_EFFECT_MODE,{0});
        add(ANDROID_CONTROL_SCENE_MODE,{0});
        add(ANDROID_CONTROL_VIDEO_STABILIZATION_MODE,{0});
        add(ANDROID_FLASH_MODE,{0});
        add(ANDROID_LENS_FOCAL_LENGTH,{4});
        add(ANDROID_SCALER_CROP_REGION,{0,0,640,480});
        add(ANDROID_JPEG_QUALITY,{85});
        add(ANDROID_JPEG_THUMBNAIL_SIZE,{0,0});
        add(ANDROID_JPEG_THUMBNAIL_QUALITY,{85});
        add(ANDROID_JPEG_ORIENTATION,{0});
        add(ANDROID_STATISTICS_FACE_DETECT_MODE,{0});
        add(ANDROID_NOISE_REDUCTION_MODE,{0});
        add(ANDROID_COLOR_CORRECTION_ABERRATION_MODE,{0});
    }
    void result(int64_t ts,int size) {
        settings(1);
        add(ANDROID_CONTROL_AF_STATE,{0});
        add(ANDROID_CONTROL_AE_STATE,{2});
        add(ANDROID_CONTROL_AWB_STATE,{2});
        add(ANDROID_FLASH_STATE,{0});
        add(ANDROID_LENS_STATE,{0});
        add(ANDROID_SENSOR_TIMESTAMP,{ts});
        add(ANDROID_SENSOR_FRAME_DURATION,{33333333});
        add(ANDROID_REQUEST_PIPELINE_DEPTH,{2});
        add(ANDROID_JPEG_SIZE,{size});
    }
    void characteristics() {
        add(ANDROID_DISTORTION_CORRECTION_AVAILABLE_MODES,{0});
        add(ANDROID_INFO_SUPPORTED_HARDWARE_LEVEL,{0});
        add(ANDROID_LENS_FACING,{1});
        add(ANDROID_LENS_INFO_AVAILABLE_FOCAL_LENGTHS,{4});
        add(ANDROID_LENS_INFO_AVAILABLE_APERTURES,{2});
        add(ANDROID_LENS_INFO_AVAILABLE_OPTICAL_STABILIZATION,{0});
        add(ANDROID_LENS_INFO_MINIMUM_FOCUS_DISTANCE,{0});
        add(ANDROID_LENS_INFO_FOCUS_DISTANCE_CALIBRATION,{0});
        add(ANDROID_FLASH_INFO_AVAILABLE,{0});
        add(ANDROID_SENSOR_ORIENTATION,{90});
        add(ANDROID_SENSOR_INFO_PIXEL_ARRAY_SIZE,{640,480});
        add(ANDROID_SENSOR_INFO_ACTIVE_ARRAY_SIZE,{0,0,640,480});
        add(ANDROID_SENSOR_INFO_PRE_CORRECTION_ACTIVE_ARRAY_SIZE,{0,0,640,480});
        add(ANDROID_SENSOR_INFO_PHYSICAL_SIZE,{4,3});
        add(ANDROID_SENSOR_INFO_TIMESTAMP_SOURCE,{1});
        add(ANDROID_SENSOR_INFO_MAX_FRAME_DURATION,{100000000});
        add(ANDROID_SENSOR_INFO_SENSITIVITY_RANGE,{100,800});
        add(ANDROID_SENSOR_INFO_EXPOSURE_TIME_RANGE,{100000,66000000});
        add(ANDROID_CONTROL_AVAILABLE_MODES,{1});
        add(ANDROID_CONTROL_AE_AVAILABLE_MODES,{1});
        add(ANDROID_CONTROL_AE_AVAILABLE_ANTIBANDING_MODES,{0});
        add(ANDROID_CONTROL_AE_AVAILABLE_TARGET_FPS_RANGES,{10,30,30,30});
        add(ANDROID_CONTROL_AE_COMPENSATION_RANGE,{0,0});
        put(ANDROID_CONTROL_AE_COMPENSATION_STEP,std::vector<camera_metadata_rational_t>{{0,1}});
        add(ANDROID_CONTROL_AE_LOCK_AVAILABLE,{0});
        add(ANDROID_CONTROL_AWB_LOCK_AVAILABLE,{0});
        add(ANDROID_CONTROL_AF_AVAILABLE_MODES,{0});
        add(ANDROID_CONTROL_AWB_AVAILABLE_MODES,{1});
        add(ANDROID_CONTROL_AVAILABLE_EFFECTS,{0});
        add(ANDROID_CONTROL_AVAILABLE_SCENE_MODES,{0});
        add(ANDROID_CONTROL_AVAILABLE_VIDEO_STABILIZATION_MODES,{0});
        add(ANDROID_CONTROL_MAX_REGIONS,{0,0,0});
        add(ANDROID_STATISTICS_INFO_AVAILABLE_FACE_DETECT_MODES,{0});
        add(ANDROID_STATISTICS_INFO_MAX_FACE_COUNT,{0});
        add(ANDROID_COLOR_CORRECTION_AVAILABLE_ABERRATION_MODES,{0});
        add(ANDROID_NOISE_REDUCTION_AVAILABLE_NOISE_REDUCTION_MODES,{0});
        add(ANDROID_JPEG_MAX_SIZE,{524288});
        add(ANDROID_JPEG_AVAILABLE_THUMBNAIL_SIZES,{0,0,160,120});
        add(ANDROID_SCALER_AVAILABLE_STREAM_CONFIGURATIONS,{34,640,480,0,35,640,480,0,33,640,480,0});
        add(ANDROID_SCALER_AVAILABLE_MIN_FRAME_DURATIONS,{34,640,480,33333333,35,640,480,33333333,33,640,480,33333333});
        add(ANDROID_SCALER_AVAILABLE_STALL_DURATIONS,{34,640,480,0,35,640,480,0,33,640,480,33333333});
        add(ANDROID_SCALER_AVAILABLE_MAX_DIGITAL_ZOOM,{1});
        add(ANDROID_SCALER_CROPPING_TYPE,{0});
        add(ANDROID_REQUEST_MAX_NUM_OUTPUT_STREAMS,{0,3,1});
        add(ANDROID_REQUEST_MAX_NUM_INPUT_STREAMS,{0});
        add(ANDROID_REQUEST_PIPELINE_MAX_DEPTH,{3});
        add(ANDROID_REQUEST_PARTIAL_RESULT_COUNT,{1});
        add(ANDROID_REQUEST_AVAILABLE_CAPABILITIES,{0});
        add(ANDROID_SYNC_MAX_LATENCY,{-1});
        Metadata req,res;
        req.settings(1); res.result(0,0);
        put(ANDROID_REQUEST_AVAILABLE_REQUEST_KEYS,req.keys);
        put(ANDROID_REQUEST_AVAILABLE_RESULT_KEYS,res.keys);
        auto list=keys;
        list.push_back(ANDROID_REQUEST_AVAILABLE_CHARACTERISTICS_KEYS);
        put(ANDROID_REQUEST_AVAILABLE_CHARACTERISTICS_KEYS,list);
    }
};
