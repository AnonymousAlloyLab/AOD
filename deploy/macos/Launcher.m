// AOD.app owns one loopback server. The app bundle stays read-only.
#import <Cocoa/Cocoa.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>

static volatile sig_atomic_t stopping;
static void requestStop(int sig) { (void)sig; stopping = 1; }

static NSTask *startServer(NSArray<NSString *> *options, void (^onExit)(NSTask *)) {
    NSURL *root = [NSBundle.mainBundle.resourceURL URLByAppendingPathComponent:@"AOD"];
    NSString *java = [root.path stringByAppendingPathComponent:@"runtime/java/Contents/Home"];
    NSString *bin = [java stringByAppendingPathComponent:@"bin"];
    NSFileManager *files = NSFileManager.defaultManager;
    if (![files isExecutableFileAtPath:[bin stringByAppendingPathComponent:@"java"]]) return nil;
    NSMutableDictionary *env = NSProcessInfo.processInfo.environment.mutableCopy;
    [env removeObjectsForKeys:@[@"JAVA_TOOL_OPTIONS", @"JDK_JAVA_OPTIONS", @"_JAVA_OPTIONS"]];
    env[@"JAVA_HOME"] = java;
    env[@"PATH"] = bin;
    if (![env[@"SSL_CERT_FILE"] length] && [files isReadableFileAtPath:@"/etc/ssl/cert.pem"]) {
        env[@"SSL_CERT_FILE"] = @"/etc/ssl/cert.pem";
    }

    NSTask *task = [[NSTask alloc] init];
    task.currentDirectoryURL = root;
    task.executableURL = [root URLByAppendingPathComponent:@"runtime/python/bin/python3"];
    task.environment = env;
    task.arguments = [@[@"-E", @"-s", @"-B", @"-X", @"utf8", @"run.py"]
                      arrayByAddingObjectsFromArray:options];
    task.standardInput = NSFileHandle.fileHandleWithNullDevice;
    task.standardError = NSFileHandle.fileHandleWithNullDevice;
    task.standardOutput = [NSPipe pipe];
    task.terminationHandler = onExit;
    return [task launchAndReturnError:NULL] ? task : nil;
}

static BOOL ready(NSTask *task, NSURL *site) {
    if (!task.running) return NO;
    // Only our own child's flushed startup line confirms it bound this port.
    // An HTTP response alone could come from another AOD instance.
    NSPipe *pipe = task.standardOutput;
    NSFileHandle *output = pipe.fileHandleForReading;
    struct pollfd fd = {output.fileDescriptor, POLLIN, 0};
    if (poll(&fd, 1, 90000) <= 0) return NO;
    NSString *banner = [[NSString alloc] initWithData:output.availableData encoding:NSUTF8StringEncoding];
    if (![banner hasPrefix:@"Loaded "] ||
        ![banner hasSuffix:[NSString stringWithFormat:@" submissions. Open %@\n", site.absoluteString]]) return NO;

    NSURLSessionConfiguration *config = NSURLSessionConfiguration.ephemeralSessionConfiguration;
    config.connectionProxyDictionary = @{};
    config.timeoutIntervalForResource = 10;
    NSURLSession *session = [NSURLSession sessionWithConfiguration:config];
    dispatch_semaphore_t finished = dispatch_semaphore_create(0);
    __block BOOL ok = NO;
    NSURL *meta = [site URLByAppendingPathComponent:@"api/meta"];
    [[session dataTaskWithURL:meta completionHandler:^(NSData *data, NSURLResponse *response, NSError *error) {
        if (!error && [(NSHTTPURLResponse *)response statusCode] == 200 && data) {
            id info = [NSJSONSerialization JSONObjectWithData:data options:0 error:NULL];
            ok = [info isKindOfClass:NSDictionary.class] &&
                 [info[@"total"] integerValue] > 0 && [info[@"targetCount"] integerValue] > 0;
        }
        dispatch_semaphore_signal(finished);
    }] resume];
    long timedOut = dispatch_semaphore_wait(finished, dispatch_time(DISPATCH_TIME_NOW, 12 * NSEC_PER_SEC));
    [session invalidateAndCancel];
    return !timedOut && ok && task.running;
}

static void stopServer(NSTask *task) {
    if (!task.running) return;
    // Python handles SIGINT, closes the listener and reaps both Java workers.
    [task interrupt];
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 5 * NSEC_PER_SEC),
                   dispatch_get_global_queue(QOS_CLASS_DEFAULT, 0), ^{
        if (task.running) [task terminate];
    });
    [task waitUntilExit];
}

@interface Launcher : NSObject <NSApplicationDelegate>
@property (strong) NSTask *server;
@property (strong) NSURL *site;
@property (strong) NSWindow *window;
@property (strong) NSTextField *title;
@property (strong) NSTextField *status;
@property (strong) NSButton *open;
@end

@implementation Launcher
- (void)openBrowser:(id)sender {
    if (self.open.enabled && self.server.running) {
        [NSWorkspace.sharedWorkspace openURL:self.site];
    }
}

- (void)failed {
    self.open.enabled = NO;
    self.title.stringValue = @"AOD isn’t running";
    self.status.stringValue = [NSString stringWithFormat:
        @"Check your local settings and quit any other app using port %@, then reopen AOD.", self.site.port];
}

- (void)applicationDidFinishLaunching:(NSNotification *)note {
    NSMenu *bar = [[NSMenu alloc] init];
    NSMenuItem *item = [[NSMenuItem alloc] init];
    [bar addItem:item];
    item.submenu = [[NSMenu alloc] initWithTitle:@"AOD"];
    [item.submenu addItemWithTitle:@"Quit AOD" action:@selector(terminate:) keyEquivalent:@"q"];
    NSApp.mainMenu = bar;

    self.window = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, 432, 176)
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable
        backing:NSBackingStoreBuffered defer:NO];
    self.window.title = @"AOD · Output-directed debugging";
    self.window.releasedWhenClosed = NO;
    self.title = [NSTextField labelWithString:@"Starting AOD…"];
    self.title.font = [NSFont systemFontOfSize:19 weight:NSFontWeightSemibold];
    self.title.frame = NSMakeRect(24, 122, 384, 28);
    self.status = [NSTextField wrappingLabelWithString:@"Loading the Alloy examples on this Mac."];
    self.status.frame = NSMakeRect(24, 62, 384, 52);
    self.status.selectable = YES;
    self.open = [NSButton buttonWithTitle:@"Open in Browser" target:self action:@selector(openBrowser:)];
    self.open.enabled = NO;
    self.open.keyEquivalent = @"\r";
    self.open.frame = NSMakeRect(247, 17, 166, 34);
    NSButton *quit = [NSButton buttonWithTitle:@"Quit AOD" target:NSApp action:@selector(terminate:)];
    quit.frame = NSMakeRect(18, 17, 110, 34);
    for (NSView *view in @[self.title, self.status, self.open, quit]) [self.window.contentView addSubview:view];
    [self.window center];
    [self.window makeKeyAndOrderFront:nil];

    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        BOOL ok = ready(self.server, self.site);
        dispatch_async(dispatch_get_main_queue(), ^{
            if (stopping) return;
            if (!ok || !self.server.running) {
                [self failed];
                stopServer(self.server);
                return;
            }
            self.title.stringValue = @"AOD is running on this Mac";
            self.status.stringValue = [NSString stringWithFormat:@"%@\nKeep this window open while working.", self.site.absoluteString];
            self.open.enabled = YES;
            [self openBrowser:nil];
        });
    });
}

- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication *)app { return YES; }
- (void)applicationWillTerminate:(NSNotification *)note {
    stopping = 1;
    stopServer(self.server);
}
@end

int main(void) {
    @autoreleasepool {
        BOOL smoke = NO, headless = NO;
        NSInteger port = 8791;
        NSMutableArray *options = [NSMutableArray array];
        NSArray<NSString *> *args = NSProcessInfo.processInfo.arguments;
        for (NSUInteger i = 1; i < args.count; i++) {
            NSString *opt = args[i];
            if ([opt isEqualToString:@"--smoke-test"]) smoke = YES;
            else if ([opt isEqualToString:@"--headless"]) headless = YES;
            else if ([opt isEqualToString:@"--port"] && ++i < args.count) {
                port = args[i].integerValue;
                if (port < 1 || port > 65535 || ![args[i] isEqualToString:@(port).stringValue]) return 2;
            } else if ([opt isEqualToString:@"--config"] && ++i < args.count) {
                NSString *path = [NSURL fileURLWithPath:args[i].stringByExpandingTildeInPath].path;
                [options addObjectsFromArray:@[opt, path]];
            } else if ([opt hasPrefix:@"--"]) return 2;
        }
        [options addObjectsFromArray:@[@"--port", @(port).stringValue]];
        NSURL *site = [NSURL URLWithString:[NSString stringWithFormat:@"http://127.0.0.1:%ld/", (long)port]];
        if (headless || smoke) {
            signal(SIGINT, requestStop);
            signal(SIGTERM, requestStop);
            NSTask *server = startServer(options, nil);
            BOOL ok = ready(server, site);
            if (ok) {
                printf("AOD ready at %s\n", site.absoluteString.UTF8String);
                fflush(stdout);
                if (!smoke) {
                    while (!stopping && server.running) [NSThread sleepForTimeInterval:0.1];
                    ok = stopping;
                }
            } else {
                fputs("AOD could not start. Check the port and local configuration.\n", stderr);
            }
            stopServer(server);
            return ok ? 0 : 1;
        }
        NSApplication *app = NSApplication.sharedApplication;
        [app setActivationPolicy:NSApplicationActivationPolicyRegular];
        __attribute__((objc_precise_lifetime)) Launcher *delegate = [[Launcher alloc] init];
        delegate.site = site;
        __weak Launcher *owner = delegate;
        delegate.server = startServer(options, ^(NSTask *ended) {
            (void)ended;
            dispatch_async(dispatch_get_main_queue(), ^{ if (!stopping) [owner failed]; });
        });
        app.delegate = delegate;
        [app run];
    }
    return 0;
}
