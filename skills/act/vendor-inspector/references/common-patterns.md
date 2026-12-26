# Common Third-Party Package Usage Patterns

## PHP Testing Libraries

### WP_Mock
```php
// Function mocking
WP_Mock::userFunction('function_name', [
    'times' => 1,
    'args' => ['expected', 'args'],
    'return' => 'value'
]);

// Passthrough functions
WP_Mock::passthruFunction('__');

// Filters
WP_Mock::onFilter('filter_name')
    ->with('value')
    ->reply('modified_value');

// Actions
WP_Mock::expectActionAdded('action_name', 'callback', 10, 2);
```

### PHPUnit with Mockery
```php
// Creating mocks
$mock = Mockery::mock(ClassName::class);

// Method expectations
$mock->shouldReceive('methodName')
    ->once()
    ->with('arg')
    ->andReturn('value');

// Partial mocks
$mock = Mockery::mock(ClassName::class)->makePartial();
```

### Laravel Testing
```php
// HTTP testing
$response = $this->get('/endpoint');
$response->assertStatus(200);

// Database assertions
$this->assertDatabaseHas('table', ['column' => 'value']);

// Mock facades
Queue::fake();
Queue::assertPushed(JobClass::class);
```

## JavaScript Testing Libraries

### Jest
```javascript
// Mock modules
jest.mock('./module');

// Mock functions
const mockFn = jest.fn().mockReturnValue('value');

// Assertions
expect(result).toBe(expected);
expect(mockFn).toHaveBeenCalledWith(arg);
```

### Vue Test Utils
```javascript
// Mount components
const wrapper = mount(Component, {
    props: { prop: 'value' }
});

// Find elements
const button = wrapper.find('button');

// Trigger events
await button.trigger('click');
```

## Common Mistakes to Avoid

### 1. Wrong Method Names
❌ `WP_Mock::mockFunction()` (doesn't exist)
✅ `WP_Mock::userFunction()`

### 2. Incorrect Parameter Order
❌ `userFunction('return' => 'value', 'times' => 1)`
✅ `userFunction('func', ['times' => 1, 'return' => 'value'])`

### 3. Wrong Mock Object Methods
❌ `$mock->expects('method')` (PHPUnit syntax in Mockery)
✅ `$mock->shouldReceive('method')` (Mockery syntax)

### 4. Assuming API from Documentation
- Documentation may be outdated
- Always verify with actual source code
- Check the version being used in composer.json/package.json

## Verification Checklist

Before implementing with a third-party package:
- [ ] Located the actual class file in vendor/node_modules
- [ ] Read the method signature (parameters, types, return)
- [ ] Checked visibility (public/private/protected)
- [ ] Verified static vs instance method
- [ ] Looked at usage in package's own tests (if unclear)
- [ ] Confirmed version compatibility with project
