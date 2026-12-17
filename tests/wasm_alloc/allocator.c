// Link against C's wasm32 signatures. Let Node record the arguments.
#include <stddef.h>
#include <stdint.h>

#define OBSERVE(name)                                                          \
  __attribute__((import_module("allocator"), import_name(#name)))
OBSERVE(get_block) void *get_block(size_t);
OBSERVE(get_zeroed) void *get_zeroed(size_t, size_t);
OBSERVE(resize) void *resize(void *, size_t);
OBSERVE(get_aligned) void *get_aligned(size_t, size_t);
OBSERVE(release) void release(void *);
OBSERVE(output) ptrdiff_t output(int, const void *, size_t);

void *malloc(size_t n) { return get_block(n); }
void *calloc(size_t n, size_t s) { return get_zeroed(n, s); }
void *realloc(void *p, size_t n) { return resize(p, n); }
void *aligned_alloc(size_t a, size_t n) { return get_aligned(a, n); }
void free(void *p) { release(p); }
ptrdiff_t write(int fd, const void *p, size_t n) { return output(fd, p, n); }
void abort(void) { __builtin_trap(); }

// A function passed to C still takes Vx's 64-bit usize.
void *invoke(void *(*f)(uint64_t), uint64_t n) { return f(n); }
