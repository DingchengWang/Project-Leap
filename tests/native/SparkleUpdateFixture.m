#import <Cocoa/Cocoa.h>
// Compile the unchanged production bridge in this translation unit so callback
// contract tests need no test-only ABI or switches in the shipped library.
#import "../../native/sparkle_bridge.m"

static NSString *reportPath;
static void record(NSDictionary *value) {
    NSData *json = [NSJSONSerialization dataWithJSONObject:value options:0 error:nil];
    NSFileHandle *file = [NSFileHandle fileHandleForWritingAtPath:reportPath];
    [file seekToEndOfFile];
    [file writeData:json];
    [file writeData:[@"\n" dataUsingEncoding:NSUTF8StringEncoding]];
    [file closeFile];
}

static NSDictionary *bridgeState(void) {
    NSData *data = [[NSString stringWithUTF8String:leap_sparkle_state_json()] dataUsingEncoding:NSUTF8StringEncoding];
    return [NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
}

static void require(BOOL condition, NSString *label) {
    if (!condition) {
        record(@{@"event": @"assertion_failed", @"check": label, @"state": bridgeState()});
        exit(3);
    }
}

@interface FixtureItem : NSObject
@property(copy) NSString *versionString;
@property(getter=isInformationOnlyUpdate) BOOL informationOnlyUpdate;
@end
@implementation FixtureItem
@end
@interface FixtureUpdateState : NSObject
@property SPUUserUpdateStage stage;
@end
@implementation FixtureUpdateState
@end

static void callbackContracts(void) {
    driver = [LeapUpdateDriver new];
    delegate = [LeapUpdaterDelegate new];
    // These delegate callbacks do not inspect their sender.
    SPUUpdater *sender = (SPUUpdater *)(id)[NSObject new];
    expectedBuild = @"2";
    FixtureItem *fixtureItem = [FixtureItem new];
    fixtureItem.versionString = @"2";
    SUAppcastItem *item = (SUAppcastItem *)(id)fixtureItem;
    FixtureUpdateState *fixtureState = [FixtureUpdateState new];
    __block NSInteger choices = 0;
    __block NSInteger relaunches = 0;
    void (^choice)(SPUUserUpdateChoice) = ^(SPUUserUpdateChoice value) {
        require(value == SPUUserUpdateChoiceInstall, @"valid choice");
        choices++;
    };
    leap_sparkle_set_installation_busy(1);
    for (NSNumber *stage in @[@(SPUUserUpdateStageNotDownloaded), @(SPUUserUpdateStageDownloaded)]) {
        fixtureState.stage = stage.integerValue;
        [driver showUpdateFoundWithAppcastItem:item state:(SPUUserUpdateState *)(id)fixtureState reply:choice];
        require(![bridgeState()[@"restart_ready"] boolValue], @"download is not restart-gated");
    }
    require(choices == 2, @"busy does not block download choices");
    [driver showReadyToInstallAndRelaunch:choice];
    NSString *token = bridgeState()[@"restart_token"];
    require(token.length != 0 && choices == 2, @"ready holds install");
    require(leap_sparkle_confirm_restart(token.UTF8String) == 0, @"busy confirmation rejected");
    leap_sparkle_set_installation_busy(0);
    require(choices == 2, @"idle never auto-confirms");
    require(leap_sparkle_confirm_restart("stale") == 0, @"wrong token rejected");
    __block int backgroundResult = 0;
    dispatch_semaphore_t completed = dispatch_semaphore_create(0);
    NSThread *background = [[NSThread alloc] initWithBlock:^{
        backgroundResult = leap_sparkle_confirm_restart(token.UTF8String);
        dispatch_semaphore_signal(completed);
    }];
    [background start];
    require(dispatch_semaphore_wait(completed, dispatch_time(DISPATCH_TIME_NOW, 5 * NSEC_PER_SEC)) == 0, @"background check finished");
    require(backgroundResult == -2 && choices == 2, @"background confirmation rejected");
    require(leap_sparkle_confirm_restart(token.UTF8String) == 1 && choices == 3, @"one install confirmation");
    require(leap_sparkle_confirm_restart(token.UTF8String) == 0 && choices == 3, @"duplicate confirmation rejected");
    require(![bridgeState()[@"restart_ready"] boolValue] && [bridgeState()[@"restart_token"] length] == 0, @"consumed token cleared");
    require(![delegate updater:sender shouldPostponeRelaunchForUpdate:item untilInvokingBlock:^{ relaunches++; }], @"confirmed install has no second countdown");
    leap_sparkle_set_installation_busy(1);
    require([delegate updater:sender shouldPostponeRelaunchForUpdate:item untilInvokingBlock:^{ relaunches++; }], @"new busy state revokes approval");
    token = bridgeState()[@"restart_token"];
    leap_sparkle_set_installation_busy(0);
    require(relaunches == 0, @"idle never releases postponed relaunch");
    require(leap_sparkle_confirm_restart(token.UTF8String) == 1 && relaunches == 1, @"postponed relaunch confirms once");
    require(leap_sparkle_confirm_restart(token.UTF8String) == 0, @"postponed token cannot repeat");
    fixtureState.stage = SPUUserUpdateStageInstalling;
    [driver showUpdateFoundWithAppcastItem:item state:(SPUUserUpdateState *)(id)fixtureState reply:choice];
    token = bridgeState()[@"restart_token"];
    require(choices == 3 && token.length != 0, @"resumed Installing holds even while idle");
    [driver dismissUpdateInstallation];
    require(leap_sparkle_confirm_restart(token.UTF8String) == 0, @"dismiss invalidates token");
    [driver showUpdateFoundWithAppcastItem:item state:(SPUUserUpdateState *)(id)fixtureState reply:choice];
    NSString *replacement = bridgeState()[@"restart_token"];
    require(![replacement isEqualToString:token] && leap_sparkle_confirm_restart(token.UTF8String) == 0, @"new readiness rejects old token");
    require(leap_sparkle_confirm_restart(replacement.UTF8String) == 1 && choices == 4, @"resumed install confirms once");
    NSError *error = [NSError errorWithDomain:@"fixture" code:99 userInfo:@{NSLocalizedDescriptionKey:@"isolated callback failure"}];
    for (NSString *failure in @[@"user_driver", @"abort", @"finish"]) {
        lastErrorCode = 0;
        checkRequested = YES;
        [driver showReadyToInstallAndRelaunch:choice];
        token = bridgeState()[@"restart_token"];
        if ([failure isEqualToString:@"user_driver"]) [driver showUpdaterError:error acknowledgement:^{}];
        else if ([failure isEqualToString:@"abort"]) [delegate updater:sender didAbortWithError:error];
        else [delegate updater:sender didFinishUpdateCycleForUpdateCheck:SPUUpdateCheckUpdates error:error];
        require(leap_sparkle_confirm_restart(token.UTF8String) == 0 && choices == 4, @"failure invalidates pending continuation");
        require(![bridgeState()[@"restart_ready"] boolValue] && [bridgeState()[@"restart_token"] length] == 0, @"failure clears published gate");
    }
    lastErrorCode = 0;
    fixtureItem.versionString = @"3";
    require([delegate updater:sender shouldPostponeRelaunchForUpdate:item untilInvokingBlock:^{ relaunches++; }], @"mismatched relaunch stopped");
    require([bridgeState()[@"status"] isEqualToString:@"failed"] && ![bridgeState()[@"restart_ready"] boolValue], @"mismatched relaunch cannot be confirmed");
    record(@{@"event": @"callback_contracts_passed", @"choices": @(choices), @"relaunches": @(relaunches)});
}

int main(void) {
    @autoreleasepool {
        NSApplication *app = NSApplication.sharedApplication;
        NSBundle *bundle = NSBundle.mainBundle;
        reportPath = [bundle objectForInfoDictionaryKey:@"FixtureReportPath"];
        NSString *build = [bundle objectForInfoDictionaryKey:@"CFBundleVersion"];
        NSString *scenario = [bundle objectForInfoDictionaryKey:@"FixtureScenario"];
        if (![build isEqualToString:@"2"]) {
            NSString *fixtureHome = [[bundle objectForInfoDictionaryKey:@"FixtureHomePath"] stringByResolvingSymlinksInPath];
            NSString *actualHome = NSHomeDirectory().stringByResolvingSymlinksInPath;
            record(@{@"event": @"isolation", @"expected_home": fixtureHome, @"actual_home": actualHome});
            require([actualHome isEqualToString:fixtureHome], @"isolated Foundation home");
        }
        if ([scenario isEqualToString:@"callback_contract"]) {
            callbackContracts();
            return 0;
        }
        if ([build isEqualToString:@"2"]) {
            record(@{@"event": @"relaunched", @"build": build});
            return 0;
        }
        [app setActivationPolicy:NSApplicationActivationPolicyAccessory];
        record(@{@"event": @"launched", @"build": build, @"start": @(leap_sparkle_start())});
        leap_sparkle_check();
        __block BOOL installStarted = NO;
        __block BOOL released = NO;
        __block BOOL confirmed = NO;
        __block NSString *lastStatus = @"";
        __block NSString *readyToken;
        __block NSInteger lastSecond = 0;
        __block NSTimeInterval readyAt = 0;
        __block NSTimeInterval releasedAt = 0;
        NSTimeInterval startedAt = NSDate.timeIntervalSinceReferenceDate;
        [NSTimer scheduledTimerWithTimeInterval:0.05 repeats:YES block:^(NSTimer *timer) {
            NSDictionary *state = bridgeState();
            NSString *current = state[@"status"];
            if (![current isEqualToString:lastStatus]) {
                record(state);
                lastStatus = current;
            }
            if ([current isEqualToString:@"available"] && ![state[@"session_in_progress"] boolValue] && !installStarted) {
                installStarted = YES;
                leap_sparkle_set_installation_busy(1);
                NSString *target = [scenario isEqualToString:@"plan_mismatch"] ? @"3" : state[@"available_build"];
                NSString *feed = [scenario isEqualToString:@"feed_mismatch"] ? @"https://example.invalid/other.xml" : state[@"feed_url"];
                NSString *host = [scenario isEqualToString:@"host_mismatch"] ? @"0" : state[@"host_build"];
                int result = leap_sparkle_install(target.UTF8String, feed.UTF8String, host.UTF8String);
                record(@{@"event": @"install_requested", @"accepted": @(result)});
            }
            if ([state[@"restart_ready"] boolValue] && !confirmed) {
                if (readyAt == 0) {
                    readyAt = NSDate.timeIntervalSinceReferenceDate;
                    readyToken = state[@"restart_token"];
                    require(readyToken.length != 0, @"real ready token exists");
                    require(leap_sparkle_confirm_restart(readyToken.UTF8String) == 0, @"real busy confirmation refused");
                    record(@{@"event": @"busy_confirmation_rejected"});
                }
                require([state[@"restart_token"] isEqualToString:readyToken], @"one countdown per ready update");
                if (!released && NSDate.timeIntervalSinceReferenceDate - readyAt >= 1.0) {
                    record(@{@"event": @"idle_released", @"waited_seconds": @(NSDate.timeIntervalSinceReferenceDate - readyAt)});
                    released = YES;
                    leap_sparkle_set_installation_busy(0);
                    releasedAt = NSDate.timeIntervalSinceReferenceDate;
                    require([bridgeState()[@"restart_ready"] boolValue], @"real idle did not auto-release");
                    require(leap_sparkle_confirm_restart("invalid-token") == 0, @"real stale confirmation refused");
                }
                if (released) {
                    NSTimeInterval elapsed = NSDate.timeIntervalSinceReferenceDate - releasedAt;
                    NSInteger second = MAX(0, 3 - (NSInteger)elapsed);
                    if (second > 0 && second != lastSecond) {
                        lastSecond = second;
                        record(@{@"event": @"restart_countdown", @"seconds": @(second)});
                    }
                    if (elapsed >= 3.0) {
                        confirmed = YES;
                        record(@{@"event": @"restart_confirmation", @"waited_seconds": @(elapsed)});
                        require(leap_sparkle_confirm_restart(readyToken.UTF8String) == 1, @"real current token accepted");
                        require(leap_sparkle_confirm_restart(readyToken.UTF8String) == 0, @"real duplicate confirmation refused");
                        record(@{@"event": @"restart_confirmed_once"});
                    }
                }
            }
            if ([current isEqualToString:@"failed"] || [current isEqualToString:@"no_update"]) {
                [timer invalidate];
                [app terminate:nil];
            }
            if (NSDate.timeIntervalSinceReferenceDate - startedAt > 60) {
                record(@{@"event": @"timeout"});
                [timer invalidate];
                [app terminate:nil];
            }
        }];
        [app run];
    }
    return 0;
}
