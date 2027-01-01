// Mach-O links the Blood runtime's initializer before the C adapter's
// constructors. +load runs earlier, while closed descriptors and ignored
// signals still reflect the caller. No Foundation or application startup.
extern void blush_remember_entry(void);

__attribute__((objc_root_class))
@interface BlushProcessEntry
@end

@implementation BlushProcessEntry
+ (void)load { blush_remember_entry(); }
@end
