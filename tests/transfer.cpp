// Local profiling only. Compile beside pbtest with its object files except main.cpp.
#define main pbtest_main
#include "main.cpp"
#undef main

int main(int argc, char** argv)
{
    EglContext context;
    if (!context.create(true)) return 1;
    constexpr int w = 924, h = 576;
    Rig rig(w,h);
    std::string error;
    if (!rig.init(std::vector<std::string>(argv+1, argv+argc), error)) return 1;
    std::vector<float> pixels(w*h*4, 0.5f), out(w*h*4);
    for (int i=3; i<w*h*4; i+=4) pixels[i]=1;
    using Clock = std::chrono::steady_clock;
    double upload=0, draw=0, read=0;
    for (int i=-20; i<200; ++i) {
        glFinish();
        auto a=Clock::now();
        rig.upload(pixels);
        glFinish();
        auto b=Clock::now();
        glBindFramebuffer(GL_FRAMEBUFFER, rig.framebuffer());
        glViewport(0,0,w,h);
        glClear(GL_COLOR_BUFFER_BIT);
        if (!rig.process(rig.nextTime())) return 1;
        glFinish();
        auto c=Clock::now();
        glReadPixels(0,0,w,h,GL_RGBA,GL_FLOAT,out.data());
        glFinish();
        auto d=Clock::now();
        if (glGetError()!=GL_NO_ERROR) return 1;
        if (i>=0) {
            upload+=std::chrono::duration<double,std::milli>(b-a).count();
            draw+=std::chrono::duration<double,std::milli>(c-b).count();
            read+=std::chrono::duration<double,std::milli>(d-c).count();
        }
    }
    std::printf("upload %.4f draw %.4f read %.4f ms/field\n",upload/200,draw/200,read/200);
}
