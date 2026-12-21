// Android 13 camera provider for the x86_64 DroidDesk image.
#include <aidl/android/hardware/camera/common/Status.h>
#include <aidl/android/hardware/camera/provider/BnCameraProvider.h>
#include <aidl/android/hardware/camera/device/BnCameraDevice.h>
#include <aidl/android/hardware/camera/device/BnCameraDeviceSession.h>
#include <android/hardware_buffer.h>
#include <android/log.h>
#include <unistd.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <poll.h>
#include <map>
#include <thread>
#include <mutex>
#include "blank.h"

using namespace aidl::android::hardware::camera::provider;
using namespace aidl::android::hardware::camera::device;
using namespace aidl::android::hardware::camera::common;
using namespace aidl::android::hardware::common::fmq;
using Queue = MQDescriptor<int8_t,SynchronizedReadWrite>;
using S = ndk::ScopedAStatus;
using Bytes = std::vector<uint8_t>;
using std::vector;
using std::shared_ptr;
using std::string;
using ndk::SharedRefBase;
#include "metadata.h"

extern "C" {
int AServiceManager_addService(AIBinder*,const char*);
void ABinderProcess_joinThreadPool();
void ABinderProcess_startThreadPool();
bool ABinderProcess_setThreadPoolMaxThreadCount(uint32_t);
int AHardwareBuffer_createFromHandle(const AHardwareBuffer_Desc*,const void*,int,AHardwareBuffer**);
int I420ToABGR(const uint8_t*,int,const uint8_t*,int,const uint8_t*,int,uint8_t*,int,int,int);
int MJPGToI420(const uint8_t*,size_t,uint8_t*,int,uint8_t*,int,uint8_t*,int,int,int,int,int);
}
#define LOG(...) __android_log_print(ANDROID_LOG_WARN,"DeskCamera",__VA_ARGS__)
const string deviceName="device@1.1/internal/0";
static S unsupported(){return S::fromServiceSpecificError((int)Status::OPERATION_NOT_SUPPORTED);}
static S invalid(){return S::fromServiceSpecificError((int)Status::ILLEGAL_ARGUMENT);}
static int64_t now() {
    timespec ts{};
    clock_gettime(CLOCK_BOOTTIME,&ts);
    return ts.tv_sec*1000000000LL + ts.tv_nsec;
}

// Only the per-container root feeder may connect to init's private socket.
// No video is stored in the filesystem. Expire frames even without a clean EOF.
std::mutex frameLock;
Bytes image;
int64_t updated=0;
static bool readAll(int fd,void* buf,size_t size) {
    auto ptr=(char*)buf;
    while(size) {
        auto n=read(fd,ptr,size);
        if (n<=0) return false;
        size-=n; ptr+=n;
    }
    return true;
}
static int feed() {
    int fd=socket(AF_UNIX,SOCK_STREAM|SOCK_CLOEXEC,0);
    sockaddr_un addr{AF_UNIX,"/dev/socket/deskcam"};
    if (connect(fd,(sockaddr*)&addr,sizeof(addr))) return 1;
    char buf[32768];
    ssize_t n;
    while ((n=read(0,buf,sizeof(buf)))>0) {
        for(ssize_t pos=0;pos<n;) {
            auto wrote=write(fd,buf+pos,n-pos);
            if(wrote<=0) return 1;
            pos+=wrote;
        }
    }
    return 0;
}
static void receive(int server) {
    while (true) {
        int fd=accept4(server,nullptr,nullptr,SOCK_CLOEXEC);
        if (fd<0) { usleep(100000); continue; }
        timeval timeout{2,0};
        setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&timeout,sizeof(timeout));
        uint32_t n;
        while (readAll(fd,&n,4) && n && n<=262144) {
            Bytes next(n);
            if(!readAll(fd,next.data(),n)) break;
            std::lock_guard lock(frameLock);
            image.swap(next);
            updated=now();
        }
        ::close(fd);
        std::lock_guard lock(frameLock);
        image=Bytes();
        updated=0;
    }
}
struct Frame {
    Bytes jpeg;
    Bytes yuv;
    Frame() {
        std::lock_guard lock(frameLock);
        if (updated && now()-updated<1500000000LL) jpeg=image;
        else jpeg.assign(blank,blank+sizeof(blank));
    }
    bool render(AHardwareBuffer* buffer,int blobSize,bool rgb) {
        constexpr int w=640,h=480, area=w*h;
        constexpr auto usage=AHARDWAREBUFFER_USAGE_CPU_WRITE_OFTEN;
        if (blobSize) {
            void* dst=nullptr;
            if(blobSize<int(jpeg.size()+8) || AHardwareBuffer_lock(buffer,usage,-1,nullptr,&dst)) return false;
            memcpy(dst,jpeg.data(),jpeg.size());
            struct { uint32_t id,size; } header{255,(uint32_t)jpeg.size()};
            memcpy((char*)dst+blobSize-sizeof(header),&header,sizeof(header));
        } else {
            if(yuv.empty()) {
                yuv.resize(area*3/2);
                if(MJPGToI420(jpeg.data(),jpeg.size(),yuv.data(),w,yuv.data()+area,w/2,
                              yuv.data()+area*5/4,w/2,w,h,w,h)) { yuv.clear(); return false; }
            }
            if(rgb) {
                void* dst=nullptr;
                if(AHardwareBuffer_lock(buffer,usage,-1,nullptr,&dst)) return false;
                I420ToABGR(yuv.data(),w,yuv.data()+area,w/2,yuv.data()+area*5/4,w/2,(uint8_t*)dst,w*4,w,h);
                return AHardwareBuffer_unlock(buffer,nullptr)==0;
            }
            AHardwareBuffer_Planes planes{};
            int rc=AHardwareBuffer_lockPlanes(buffer,usage,-1,nullptr,&planes);
            if(rc) { LOG("lock %d",rc);return false; }
            if(planes.planeCount!=3) { AHardwareBuffer_unlock(buffer,nullptr);return false; }
            int pos=0;
            for(int i=0;i<3;i++) {
                auto& p=planes.planes[i];
                int width=i?w/2:w;
                for(int row=0;row<(i?h/2:h);row++) {
                    auto dst=(uint8_t*)p.data+row*p.rowStride;
                    if(p.pixelStride==1) memcpy(dst,&yuv[pos],width);
                    else for(int x=0;x<width;x++) dst[x*p.pixelStride]=yuv[pos+x];
                    pos+=width;
                }
            }
        }
        return AHardwareBuffer_unlock(buffer,nullptr)==0;
    }
};
static bool supports(const StreamConfiguration& config) {
    for(auto& st:config.streams) {
        int f=int(st.format);
        if(int(st.streamType)!=0 || (f!=33 && f!=34 && f!=35) || st.width!=640 || st.height!=480) return false;
    }
    return !config.streams.empty();
}
struct Session : BnCameraDeviceSession {
    shared_ptr<ICameraDeviceCallback> cb;
    std::mutex mutex;
    int64_t last=0;
    std::map<int,Stream> streams;
    std::map<std::pair<int,int64_t>,shared_ptr<AHardwareBuffer>> cache;
    explicit Session(shared_ptr<ICameraDeviceCallback> callback):cb(callback){}
    S close() override { std::lock_guard lock(mutex); cache.clear(); cb.reset(); return S::ok(); }
    S flush() override { std::lock_guard lock(mutex); return S::ok(); }
    S configureStreams(const StreamConfiguration& config,vector<HalStream>* out) override {
        std::lock_guard lock(mutex);
        if(!supports(config)) return invalid();
        cache.clear(); streams.clear();
        for(auto& st:config.streams) {
            streams[st.id]=st;
            HalStream h;
            h.id=st.id; h.maxBuffers=3;
            h.overrideFormat=int(st.format)==34?decltype(h.overrideFormat)(1):st.format;
            h.overrideDataSpace=st.dataSpace;
            h.producerUsage=decltype(h.producerUsage)(AHARDWAREBUFFER_USAGE_CPU_WRITE_OFTEN);
            out->push_back(h);
        }
        return S::ok();
    }
    S constructDefaultRequestSettings(RequestTemplate type, CameraMetadata* out) override {
        Metadata m; m.settings(int(type)); m.finish(out); return S::ok();
    }
    S getCaptureRequestMetadataQueue(Queue*) override {return S::ok();}
    S getCaptureResultMetadataQueue(Queue*) override {return S::ok();}
    S isReconfigurationRequired(const CameraMetadata&,const CameraMetadata&,bool* out) override {*out=false;return S::ok();}
    S signalStreamFlush(const vector<int32_t>&,int32_t) override {return S::ok();}
    S repeatingRequestEnd(int32_t,const vector<int32_t>&) override {return S::ok();}
    S switchToOffline(const vector<int32_t>&,CameraOfflineSessionInfo*,shared_ptr<ICameraOfflineSession>*) override {return unsupported();}

    bool output(const StreamBuffer& b,Frame& frame) {
        auto it=streams.find(b.streamId);
        if(it==streams.end()) return false;
        auto& stream=it->second;
        int size=int(stream.format)==33?stream.bufferSize:0;
        auto& buf=cache[{b.streamId,b.bufferId}];
        if(!b.buffer.fds.empty()) {
            // Import through Android gralloc. Clone handles, never retain borrowed FDs.
            vector<int> handle{12,(int)b.buffer.fds.size(),(int)b.buffer.ints.size()};
            for(auto& fd:b.buffer.fds) handle.push_back(fd.get());
            handle.insert(handle.end(),b.buffer.ints.begin(),b.buffer.ints.end());
            AHardwareBuffer_Desc d{};
            d.width=size?size:640; d.height=size?1:480; d.layers=1;
            d.format=size?33:(int(stream.format)==34?1:35);
            d.stride=d.width;
            d.usage=uint64_t(stream.usage)|AHARDWAREBUFFER_USAGE_CPU_WRITE_OFTEN;
            AHardwareBuffer* imported=nullptr;
            int rc=AHardwareBuffer_createFromHandle(&d,handle.data(),3,&imported);
            if(rc || !imported) {LOG("import failed %d",rc);return false;}
            buf.reset(imported,AHardwareBuffer_release);
        }
        for(auto& fd:b.acquireFence.fds) {
            pollfd p{fd.get(),POLLIN,0};
            if(poll(&p,1,500)<=0) return false;
        }
        return buf && frame.render(buf.get(),size,int(stream.format)==34);
    }
    S processCaptureRequest(const vector<CaptureRequest>& requests,const vector<BufferCache>& remove,int32_t* out) override {
        std::lock_guard lock(mutex);
        if(!cb) return invalid();
        for(auto& b:remove) cache.erase({b.streamId,b.bufferId});
        *out=0;
        for(auto& req:requests) {
            int64_t delay=last+33333333-now();
            if(delay>0) usleep(delay/1000);
            last=now();
            Frame frame;
            ShutterMsg shutter;
            shutter.frameNumber=req.frameNumber;
            shutter.timestamp=last;
            shutter.readoutTimestamp=last;
            cb->notify({NotifyMsg(shutter)});
            vector<CaptureResult> results(1);
            auto& res=results.front();
            res.frameNumber=req.frameNumber;
            res.partialResult=1;
            res.inputBuffer.streamId=-1;
            Metadata m;
            m.result(last,frame.jpeg.size()); m.finish(&res.result);
            for(auto& b:req.outputBuffers) {
                StreamBuffer target;
                target.streamId=b.streamId; target.bufferId=b.bufferId;
                if(!output(b,frame)) {
                    target.status=BufferStatus::ERROR;
                    ErrorMsg e; e.frameNumber=req.frameNumber; e.errorStreamId=b.streamId; e.errorCode=ErrorCode::ERROR_BUFFER;
                    cb->notify({NotifyMsg(e)});
                }
                res.outputBuffers.push_back(std::move(target));
            }
            cb->processCaptureResult(results);
            (*out)++;
        }
        return S::ok();
    }
};
struct Device : BnCameraDevice {
    S getCameraCharacteristics(CameraMetadata* out) override { Metadata m; m.characteristics();m.finish(out);return S::ok(); }
    S getPhysicalCameraCharacteristics(const string&,CameraMetadata*) override {return invalid();}
    S getResourceCost(CameraResourceCost* out) override {out->resourceCost=100;return S::ok();}
    S isStreamCombinationSupported(const StreamConfiguration& streams,bool* out) override {*out=supports(streams);return S::ok();}
    S open(const shared_ptr<ICameraDeviceCallback>& cb,shared_ptr<ICameraDeviceSession>* out) override {
        if(!cb) return invalid();
        *out=SharedRefBase::make<Session>(cb);
        return S::ok();
    }
    S openInjectionSession(const shared_ptr<ICameraDeviceCallback>&,shared_ptr<ICameraInjectionSession>*) override {return unsupported();}
    S setTorchMode(bool) override {return unsupported();}
    S turnOnTorchWithStrengthLevel(int32_t) override {return unsupported();}
    S getTorchStrengthLevel(int32_t*) override {return unsupported();}
};
struct Provider : BnCameraProvider {
    S setCallback(const shared_ptr<ICameraProviderCallback>&) override {return S::ok();}
    S getVendorTags(vector<VendorTagSection>*) override {return S::ok();}
    S getCameraIdList(vector<string>* out) override {out->push_back(deviceName);return S::ok();}
    S getCameraDeviceInterface(const string& name,shared_ptr<ICameraDevice>* out) override {
        if(name!=deviceName) return invalid();
        *out=SharedRefBase::make<Device>(); return S::ok();
    }
    S notifyDeviceStateChange(int64_t) override {return S::ok();}
    S getConcurrentCameraIds(vector<ConcurrentCameraIdCombination>*) override {return S::ok();}
    S isConcurrentStreamCombinationSupported(const vector<CameraIdAndStreamCombination>&,bool* out) override {*out=false;return S::ok();}
};
int main(int argc,char** argv) {
    if(argc==2 && string(argv[1])=="--feed") return feed();
    auto env=getenv("ANDROID_SOCKET_deskcam");
    if(!env || listen(atoi(env),1)) return 2;
    std::thread(receive,atoi(env)).detach();
    ABinderProcess_setThreadPoolMaxThreadCount(4);
    ABinderProcess_startThreadPool();
    auto provider=SharedRefBase::make<Provider>();
    int rc=AServiceManager_addService(provider->asBinder().get(),"android.hardware.camera.provider.ICameraProvider/internal/0");
    if(rc) {LOG("registration failed %d",rc);return 3;}
    ABinderProcess_joinThreadPool();
    return 0;
}
