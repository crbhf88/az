// Android gralloc 0.2 for the guest renderer. Reuse the original mapper and
// backing store for RGB. Provide software-mapped camera-only YUV and JPEG storage.
#include <hardware/gralloc.h>
#include <dlfcn.h>
#include <errno.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

gralloc_module_t HMI;
static gralloc_module_t *base;
typedef struct {
    alloc_device_t api;
    alloc_device_t *original;
} CameraAllocator;

static int allocate(alloc_device_t* dev,int w,int h,int fmt,int usage,buffer_handle_t* out,int* stride) {
    alloc_device_t* orig=((CameraAllocator*)dev)->original;
    if (fmt==35 && w==640 && h==480) fmt=4; // 2 bytes/pixel, enough for planar 4:2:0.
    if (fmt==33 && h==1 && w>0 && w<=1048576) fmt=4;
    return orig->alloc(orig,w,h,fmt,usage,out,stride);
}
static int release(alloc_device_t* dev,buffer_handle_t handle) {
    alloc_device_t* orig=((CameraAllocator*)dev)->original;
    return orig->free(orig,handle);
}
static int shutdownAllocator(hw_device_t* dev) {
    CameraAllocator* a=(CameraAllocator*)dev;
    int result=a->original->common.close(&a->original->common);
    free(a);
    return result;
}
static int openDevice(const hw_module_t* m,const char* name,hw_device_t** out) {
    hw_device_t* d=NULL;
    int rc=base->common.methods->open(&base->common,name,&d);
    if(rc) return rc;
    if(strcmp(name,"gpu0")) { *out=d; return 0; }
    CameraAllocator* a=calloc(1,sizeof(*a));
    if(!a) { d->close(d);return -ENOMEM; }
    a->original=(alloc_device_t*)d;
    a->api.common=*d;
    a->api.common.close=shutdownAllocator;
    a->api.alloc=allocate;
    a->api.free=release;
    *out=&a->api.common;
    return 0;
}
static int lockYuv(const gralloc_module_t* m,buffer_handle_t h,int usage,int x,int y,int w,int height,struct android_ycbcr* planes) {
    struct stat st;
    if(!h || h->numFds!=1 || !planes || fstat(h->data[0],&st) || st.st_size<640*480*3/2 ||
       x<0 || y<0 || w<0 || height<0 || x>640-w || y>480-height) return -EINVAL;
    void* raw=NULL;
    int rc=base->lock(base,h,usage,x,y,w,height,&raw);
    if(rc) return rc;
    *planes=(struct android_ycbcr){raw,(char*)raw+640*480,(char*)raw+640*480*5/4,640,320,1,{0}};
    return 0;
}
static int reg(const gralloc_module_t* m,buffer_handle_t h){return base->registerBuffer(base,h);}
static int unreg(const gralloc_module_t* m,buffer_handle_t h){return base->unregisterBuffer(base,h);}
static int mapRgb(const gralloc_module_t* m,buffer_handle_t h,int usage,int x,int y,int w,int height,void** p) {
    return base->lock(base,h,usage,x,y,w,height,p);
}
static int unmap(const gralloc_module_t* m,buffer_handle_t h){return base->unlock(base,h);}
static hw_module_methods_t methods={openDevice};
__attribute__((constructor)) static void init(void) {
#ifdef __LP64__
    void* lib=dlopen("/vendor/lib64/hw/gralloc.desk-base.so",RTLD_NOW|RTLD_LOCAL);
#else
    void* lib=dlopen("/vendor/lib/hw/gralloc.desk-base.so",RTLD_NOW|RTLD_LOCAL);
#endif
    if(!lib || !(base=dlsym(lib,"HMI"))) return;
    HMI.common=base->common;
    HMI.common.module_api_version=GRALLOC_MODULE_API_VERSION_0_2;
    HMI.common.methods=&methods;
    HMI.registerBuffer=reg;
    HMI.unregisterBuffer=unreg;
    HMI.lock=mapRgb;
    HMI.unlock=unmap;
    HMI.lock_ycbcr=lockYuv;
}
